"""Speech restraint (human-likeness round 1): the detectors of the members' speech tells, each a
pure function over one line's text, and the restraint post-pass over a line she is about to send
([talk] restraint, Pipeline._style; `restrain`). The nightly speech panel counts the tells
(turing/speech_panel.py). The word lists are generic English.

The post-pass runs its steps in order, each skipped when it would leave the line no letter or digit,
so a line is never emptied, and runs them again while a round changed the line (one step's cut can
bare another's: "Name, just saw this, sure"); the pipeline never restrains a `plain` line (her brb
or back). Every step only deletes. Steps:

- `record`, on game turns only (the channels the "What just happened" block is on): a kill or clear
  record she claims with no record among what she saw (Turn.facts, that block) loses its clause
  (`drop_unbacked_record`). Words that claim no record ("the fastest way to Dalaran", "for the
  record", "not a record"), a question ("can we beat our record?") or a goal before the claim
  ("let's try for a new record") and item links stay; Discord, DMs and voice are never touched.
- `absence`, on every channel (a false "just saw this" is false everywhere): a line that opens on
  excuses for having been away, behind a "sorry" or "omg" or none, loses them
  (`drop_false_absence`) unless she was away (`late`: her
  reply's shape is LATE, or her prompt's late note said she is only now seeing his message, and
  she was asked to say so). An excuse with a place, an activity or a question after it ("just
  got back to dalaran, where are u") is a statement, never dropped. KEEP FAST (owner,
  2026-12-05): absence is claimed only when she really was away.
- `asides`, on every channel: her stage directions go (`strip_asides`: "[moans softly]",
  "(whispering)", "*bites her lip*", and off game turns a lowercase square bracket with no "i" or
  "you": "[soft voice]"), never her own words in parentheses ("(back in a sec)", "(i think)"), a
  chat token's span ("(grabbing food brb)"), an item link, an emoticon or "(lol)". On game turns a
  bracket that names no item keeps its words (talk/items.py takes only its brackets) but for a
  direction ("[moans softly]", stage_bracket), which it leaves for this step. Typography: no word
  outside them is touched, whatever it says (no content rule).
- `vocatives`, on every channel: the forms that call him go (`drop_vocatives`: "hey Name, how
  was it" -> "hey, how was it", "of course, my king" -> "of course"): the epithets everywhere,
  his names on private lines only, never a name that is the subject or the object. About
  KEEP_VOCATIVE_P of lines keep theirs, by the line's own draw (RestraintCtx.seed).
- `hedges`, on every channel: filler hedges go (`drop_hedges`: "honestly, that was fun" -> "that
  was fun"); the ones that carry meaning ("maybe", "i think", "kinda") stay. About KEEP_HEDGE_P
  of lines keep theirs, by the line's own draw.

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
import random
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
  | \b(?:broke|beat|beaten|set|smashed|crushed)\s+(?:the|our|a|that)\s+(?:\w+\s+)?records?\b
  | \brecord[-\s]+(?:time|kill|clear|run|pull|pace|speed)s?\b
  | \b(?:fastest|quickest)\b(?!\s+(?:way|ways|route|routes|path|road|to|mount|flight|flights|portal)\b)
        (?:\s+(?:\w+\s+)?(?:kill|clear|pull|run|one|time|attempt|try)s?\b
         |[^,;.!?\n]{0,30}?\b(?:yet|ever|so\s+far)\b)
  | \bpersonal\s+bests?\b
  | \bnew\s+(?:best|pb)\b
  | \bpbs?\s+(?:on|for|in)\b
""", re.I | re.X)
# A claim the clause denies: a negation up to three words before it ("not a record", "not our
# fastest kill", "we can't beat our record")
_DENIED = re.compile(r"\b(?:not|no|never|nowhere|hardly|isn'?t|wasn'?t|ain'?t|aint|didn'?t|won'?t"
                     r"|can'?t|couldn'?t|don'?t|doesn'?t|haven'?t|hasn'?t)\b(?:\s+\S+){0,3}\s*$", re.I)
# A clause that asks (Codex on #571: "can we beat our record? pull when ready" lost its question):
# its own line holds a question mark (a run of them: a "?" in a "!?" run is surprise, and one
# starting the next line is that line's), or it opens as a question ("can we", "is that", "did you")
_ASKED = re.compile(r"(?<![!?])\?+(?![!?])"
                    r"|^\W*(?:can|could|should|shall|will|would|do|does|did|is|are|was|were|have|has|am)"
                    r"\s+(?:we|you|u|ya|they|i|he|she|it|that|this|these|those|there|y'?all)\b"
                    r"|^\W*(?:who|what|why|how|where)\b", re.I)
# Words before a claim that make it a record still to get, a goal or a plan ("let's try for a new
# record", "we might get a new record", "next time", "need to beat our record"): no claim that one
# was had. Never a cheer ("LETS GOOO new record") nor a bare "beat" ("we beat our record")
_GOAL = re.compile(r"\b(?:(?:try|trying|tried|go|going|aim|aiming|shoot|shooting)\s+for|break|breaking"
                   r"|chase|chasing|gonna|going\s+to|gotta|hope|hoping|wants?\s+to|wanna"
                   r"|(?:let'?s|lets)\s+(?:try|get|go\s+for|set|break|beat|aim|shoot|chase|see|make|hit|push)"
                   r"|(?:need|needs|try|tries|tried|trying|have|has|plan|planning)\s+to"
                   r"|could\s+get|might\s+get|may\s+get|next\s+time|before\s+the\s+record"
                   # a condition or a near miss, never a claim (re-review of #577): "if we beat the
                   # record", "we almost beat the record"
                   r"|if|when|whenever|until|till|unless|tryna|almost|nearly)\b"
                   # "once" only as a condition opening the clause before its subject ("once we
                   # beat the record"), never "we once set a record" (Codex on b633f5a5)
                   r"|^\W*(?:(?:and|but)\s+)?once\s+(?:we|you|u|i|they|he|she|it|the|our)\b"
                   # "go" only as an errand: opening the clause, after "let's", "let us", "gonna",
                   # "wanna" ("let's go beat the record"), never "our first go was our fastest kill"
                   r"|^\W*go\b|\b(?:let'?s|lets|let\s+us|gonna|wanna)\s+go\b", re.I)
# A modal right before the claim's verb is a goal too (Codex on #577): "we can beat our record",
# "we should beat our record tonight", "let us beat our record", "we'll beat our record", "to beat
# our record"; and a clause that opens on the bare verb is an imperative ("beat our record tonight,
# go"). Never a past claim: "we beat our record", "just beat the record"
_MODAL_END = re.compile(r"(?:\b(?:can|could|should|shall|will|would|might|may|must|let\s+us"
                        r"|gonna|gotta|wanna)|['’]ll)(?:\s+[\w'’]+){0,2}\s*$"
                        r"|\bto(?:\s+(?:get|set|hit|break|beat))?\s*$", re.I)
_IMPERATIVE = re.compile(r"(?:beat|break|set|smash|crush)\b", re.I)
# A fact that holds a record (episodes: "the fastest Heigan the Unclean kill yet (previous best 21 s)")
_BACKED = re.compile(r"\bfastest\b|\bprevious\s+best\b", re.I)
# An item link, raw ("|Hitem:...|h[Name]|h") or as shown ("[Name]"): never a claim, never split
_LINK = re.compile(r"\|H[^|\n]*\|h\[[^\]\n]*\]\|h|\[[^\]\n]*\]")
# A clause: its words, then the marks that end it (a full stop between two digits is a decimal)
_CLAUSE = re.compile(r"(?:[^,;.!?\n]|\.(?=\d))+(?:[,;!?\n]|\.(?!\d))*\s*|(?:[,;!?\n]|\.(?!\d))+\s*")
_SPOKEN = re.compile(r"[^\W_]")  # a letter or a digit, in any script


def _claims(clause: str) -> bool:
    """The clause (its links masked) asserts a record that the words before it neither deny nor
    plan (_planned), and the clause's own line asks nothing (_ASKED)."""
    if _ASKED.search(clause.split("\n", 1)[0]):
        return False
    return any(not _planned(clause[:m.start()], clause[m.start():]) for m in _CLAIM.finditer(clause))


def _planned(before: str, claim: str) -> bool:
    """The words before a claim deny it or make it a goal (_DENIED, _GOAL, _MODAL_END), or the
    clause opens on its bare verb, an imperative (_IMPERATIVE)."""
    if _DENIED.search(before) or _GOAL.search(before) or _MODAL_END.search(before):
        return True
    return not _SPOKEN.search(before) and bool(_IMPERATIVE.match(claim))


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
# A word of feeling an excuse may open behind ("sorry just saw this", "omg just woke up"): the drop
# reads past it; the detector (absence_opener) reads the line's own start
_LEAD_IN = re.compile(r"[ \t]*(?:omg|oh|oops|sorry)(?:[ \t]+sorry)?[,!.]*[ \t]+", re.I)


def _absence_end(text: str) -> int | None:
    """Where the excuse the line opens on ends (ABSENCE_RE), after a lead-in or none; None when
    it opens on none."""
    m = ABSENCE_RE.match(text)
    if m is not None:
        return m.end()
    lead = _LEAD_IN.match(text)
    m = ABSENCE_RE.match(text[lead.end():]) if lead is not None else None
    return None if m is None else lead.end() + m.end()


def _drop_leading_absence(text: str) -> str:
    """`text` without its leading excuse clause (drop_false_absence): a lead-in (_LEAD_IN), the
    excuse, the words that are its own (_CLAIM_TAIL), then the marks or the line break that end
    it. `text` itself with no excuse at its start, or when any other word stands before that end
    ("just got back to dalaran", "i was out farming herbs", "just saw this what time do we
    start?": a place, an activity or a question, never dropped) or a question mark ends it."""
    claim = _absence_end(text)
    if claim is None:
        return text
    masked = _LINK.sub(lambda x: "x" * len(x.group(0)), text)  # same length: spans map back
    at = _CLAIM_TAIL.match(masked, claim).end()
    end = _ABSENCE_END.search(masked, at)
    if _SPOKEN.search(masked[at:len(masked) if end is None else end.start()]):
        return text
    if end is None:
        return ""
    return text if "?" in end.group(0) else text[end.end():]


def drop_false_absence(text: str) -> str:
    """`text` without the excuses for having been away it opens on (ABSENCE_RE, behind a "sorry",
    "omg", "oh" or "oops" or none): an excuse and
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
    while _absence_end(out) is not None:
        nxt = _drop_leading_absence(out)
        if nxt == out or not _SPOKEN.search(nxt):  # left whole, or it would empty the line
            break
        out = nxt
    return out


# -- asides, vocatives and hedges (Task 19): typography, never a word outside them ---------------

KEEP_VOCATIVE_P = 0.05  # the share of lines whose vocatives stay (a draw of RestraintCtx.seed)
KEEP_HEDGE_P = 0.08     # the share of lines whose filler hedges stay (likewise; S20's 5.7% x 0.08
                        # is about 0.46%, under its 0.5% target)
_RAW_LINK = re.compile(r"\|H[^|\n]*\|h\[[^\]\n]*\]\|h")
_SHOWN_LINK = re.compile(r"\[" + _ITEM)  # an item link as shown: "[Shadowmourne]"
_MARKS = ",;:.!?…"
_JOINS = ",;:"


def _mask(text: str, links: re.Pattern) -> str:
    """`text` with each link as as many "x": same length, so spans map back, and read as a word."""
    return links.sub(lambda m: "x" * len(m.group(0)), text)


def _cut(text: str, spans: Sequence[tuple[int, int]]) -> str:
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + text[end:]
    return text


def _aside_cut(text: str, start: int, end: int) -> tuple[int, int] | None:
    """What goes with the aside at [start, end): the spaces and marks it would leave doubled or
    dangling ("ok (whispering) yes" -> "ok yes", "ok, *sighs*, fine" -> "ok, fine", "*sighs*...
    ok" -> "ok"), or its whole line when it stood alone on one. None when nothing would keep the
    words on its sides apart ("ok(whispering)yes")."""
    left, right = start, end
    while left > 0 and text[left - 1] in " \t":
        left -= 1
    while right < len(text) and text[right] in " \t":
        right += 1
    opens = left == 0 or text[left - 1] == "\n"
    if opens:  # it opens its line: a run of marks right after it goes too, never an emoticon's
        marks = right
        while marks < len(text) and text[marks] in _MARKS:
            marks += 1
        if marks > right and (marks == len(text) or text[marks] in " \t\n"):
            right = marks
            while right < len(text) and text[right] in " \t":
                right += 1
        if right < len(text) and text[right] == "\n":
            return left, right + 1  # alone on its line: the line goes, with its break
        if right == len(text):
            return max(left - 1, 0), right  # its line was the last: the break before it goes
        return left, right
    if right == len(text) or text[right] == "\n":  # it ends its line: the "," before it goes too
        while left > 0 and text[left - 1] in _JOINS + " \t":
            left -= 1
        return left, right
    if text[right] in _MARKS:  # a mark follows: the spaces before it go, and a "," before them
        while left > 0 and text[left - 1] in _JOINS + " \t":
            left -= 1
        return left, end
    if left < start:  # a space before it stays between the words
        return start, right
    if right > end or not (text[start - 1].isalnum() and text[end].isalnum()):
        return start, end
    return None


# What makes a parenthesis or a bracket a stage direction rather than her words, on positive
# evidence only (Codex on #577: when a rule is not sure, it keeps the words): it opens on a stage
# word (ASIDE_WORDS but the markers that open speech: "(note: raid at 8)") or a gesture
# (_GESTURES: "(shrugs it off)"), maybe after "she" or "he" ("she smiles"); on a physical action
# (_PHYSICAL) that a direction's words follow ("leans in close", "bites her lip"); or on an
# article or a describing word before a stage word ("a soft moan", "a pause"). Never on any other
# verb: "(looking for a healer)", "(takes a sip)" are hers
_STAGE = frozenset(ASIDE_WORDS) - {"note", "ooc", "aside"}
# a photo's nouns: alone in parentheses a fake attachment ("(photo)"), before more words her own
# ("(pic in a sec)")
_PHOTO_NOUNS = frozenset({"photo", "pic", "selfie", "screenshot", "attached"})
_BEFORE_STAGE = frozenset({"a", "an", "the", "another", "soft", "quiet", "small", "little", "tiny",
                           "big", "long", "deep", "low", "shy", "sly", "slight", "faint", "sharp",
                           "sudden", "nervous", "playful"})
_DIRECTION = frozenset({"her", "his", "my", "your", "their", "him", "you", "me", "it", "at", "in",
                        "into", "onto", "up", "out", "over", "away", "back", "down", "off", "close",
                        "closer", "a", "an", "the", "toward", "towards", "around", "against",
                        "through", "with", "for", "and", "again", "together"})
# the game's nouns in -s: a direction only before whom it is done to ("(pulls you closer)", never
# "(pulls at the boss)")
_GAME_NOUNS = frozenset({"pulls"})
_WHOM = frozenset({"you", "your", "her", "him", "his", "me", "my", "them", "their", "us"})
# an amount of time or of anything after an article is speech: "(holds a moment)"
_AMOUNT = frozenset({"while", "lot", "bit", "sec", "second", "minute", "min", "moment", "little"})
# gestures: a direction, alone or with more words ("[shrugs]", "(shrugs it off)")
_GESTURES = frozenset({
    "shrugs", "shrugging", "waves", "waving", "blinks", "blinking", "pouts", "pouting", "squeals",
    "squealing", "groans", "groaning", "snorts", "snorting", "chuckles", "chuckling", "purrs",
    "purring", "yawns", "yawning", "stretches", "stretching", "frowns", "frowning", "beams",
    "beaming", "sniffles", "sniffling", "whimpers", "whimpering", "hums", "humming", "smirking",
    "grinning", "winking", "nodding", "sighing", "gasping", "cries", "crying", "sobs", "sobbing",
    "screams", "screaming", "squirms", "squirming", "shivers", "shivering", "trembles", "trembling",
    "swoons", "swooning", "facepalms", "facepalming"})
# chat tokens: a span holding one is her speech ("(grabbing food brb)", "[afk 5]")
_CHAT = re.compile(r"(?<![\w'’])(?:brb|afk|lol|tbh|jk|pls|plz|idk|rn|omw|gtg)(?![\w'’])", re.I)


# roleplay moves that are a direction when they open the span (re-review of #577): only at a line's
# start or end or in parentheses, never her emphasis mid-sentence (_emphasis keeps "ok *takes a
# sip* sure")
_ROLEPLAY = re.compile(r"(?:takes a sip|sips|walks over|steps closer|turns around to"
                       # never "sits out" or "sits on the fence": game status and her words
                       r"|sits (?:down|next to|beside|closer|on (?:your|my|his|her))"
                       r"|twirls (?:her|his) hair|plays with (?:her|his) hair|rolls (?:her|his) eyes)\b")
# "turns around" alone is a direction only as a star span opening or ending her line ("*turns
# around* hi"), never her words ("my luck (turns around soon)")
_STAR_ROLEPLAY = re.compile(r"turns around\b")


def _directs(span: str) -> bool:
    """A parenthesis's or a bracket's words read as a stage direction, on positive evidence only
    (the comment above), never as her own words ("(back in a sec)", "(i think)", "(looking for a
    healer)")."""
    words = re.findall(r"[a-z]+(?:['’][a-z]+)*", span.casefold())
    if words[:1] in (["she"], ["he"]) and len(words) > 1:
        words = words[1:]
    if not words:
        return False
    first, nxt = words[0], words[1] if len(words) > 1 else None
    if _ROLEPLAY.match(" ".join(words)):
        return True
    if first in _STAGE or first in _GESTURES:
        return True
    if nxt is None:  # one word: a physical action ("[hugs]"), never any noun ("[boots]")
        return first in _PHYSICAL
    if first in _BEFORE_STAGE:
        return any(w in _STAGE for w in words[1:3])
    if first in _BY_HAND:
        return nxt in _WHOSE
    if first in _GAME_NOUNS:
        return nxt in _WHOM
    if first not in _PHYSICAL:
        return False
    if nxt in ("a", "an", "the") and len(words) > 2 and words[2] in _AMOUNT:
        return False
    return nxt in _DIRECTION or (len(nxt) > 3 and nxt.endswith("ly"))


# A first- or second-person word: a square bracket holding one is her speech ("[i'm not sure you
# want that]")
_PERSON = re.compile(r"(?<![\w'’])(?:i|i['’]?m|i['’]d|i['’]ll|i['’]ve|me|my|mine|myself|we|we['’]re"
                     r"|we['’]ll|we['’]ve|us|our|ours|you|you['’]?re|you['’]ll|you['’]ve|your|yours"
                     r"|yourself|u|ur|ya|y['’]?all)(?![\w'’])", re.I)


# What a square bracket that carries information holds: a label and a colon at its start ("note:",
# "side note:", "ooc:", "edit:", "ps:"), a digit (a time, a count, a score) or a question mark
_INFO = re.compile(r"^\s*[a-z][a-z'’ ]{0,24}:|\d|\?", re.I)


def _label(span: str) -> bool:
    """A square bracket's words are a label or a direction, never her speech: all lowercase, with no
    first- or second-person word ("[soft voice]", "[sleepy]"). People type parentheses for asides,
    almost never square brackets but item links, which are capitalised and never cut (ruling
    2026-12-09 on S16)."""
    return not any(w[:1].isupper() for w in span.split()) and not _PERSON.search(span)


# A physical action opening a parenthesis makes it a direction even with "you" or "me" in it
# ("(pulls you closer)"; ruling 2026-12-09): these verbs and their -ing forms, and "runs" or
# "rolls" only before whose hand or eyes ("(runs her fingers through your hair)", "(rolls her
# eyes)", never "(runs to the bank)", "(rolls need)")
_PHYSICAL = frozenset(
    {v for _, s, ing in (
        ("pull", "pulls", "pulling"), ("kiss", "kisses", "kissing"), ("hug", "hugs", "hugging"),
        ("hold", "holds", "holding"), ("lean", "leans", "leaning"), ("touch", "touches", "touching"),
        ("wrap", "wraps", "wrapping"), ("grab", "grabs", "grabbing"), ("bite", "bites", "biting"),
        ("lick", "licks", "licking"), ("stroke", "strokes", "stroking"),
        ("nuzzle", "nuzzles", "nuzzling"), ("cuddle", "cuddles", "cuddling"),
        ("press", "presses", "pressing"), ("slide", "slides", "sliding"),
        ("trace", "traces", "tracing"), ("squeeze", "squeezes", "squeezing"),
        ("caress", "caresses", "caressing"), ("tug", "tugs", "tugging"))
     for v in (s, ing)})
_BY_HAND = frozenset({"runs", "running", "rolls", "rolling"})
_WHOSE = frozenset({"her", "his", "my", "your", "their"})


def _physical(span: str) -> bool:
    """`span` opens on a physical action (_PHYSICAL), maybe after "she" or "he"."""
    words = re.findall(r"[a-z]+(?:['’][a-z]+)*", span.casefold())
    if words[:1] in (["she"], ["he"]):
        words = words[1:]
    if not words:
        return False
    return words[0] in _PHYSICAL or (words[0] in _BY_HAND and words[1:2] != [] and words[1] in _WHOSE)


def _cuttable(span: str, *, labels: bool = True) -> bool:
    """The aside `span` (with its marks) is a stage direction or a label by its own words: a
    starred one; a parenthesis whose words read as a direction (_directs) with no digit, question
    mark, label's colon (_INFO) or first- or second-person word (_PERSON: "(missing you)" is
    speech to him) but for a physical action (_physical: "(pulls you closer)"); a square
    bracket with no _INFO that reads as a direction or, with `labels`, is a label (_label).
    Never one that holds another bracket or parenthesis or a chat token (_CHAT)."""
    inner = span[1:-1]
    if "(" in inner or "[" in inner or _CHAT.search(inner):
        return False
    if span[0] == "*":
        return True
    if _INFO.search(inner):
        return False
    if span[0] == "(":
        words = inner.split()
        if len(words) > 1 and words[0].casefold() in _PHOTO_NOUNS:
            return False  # "(pic in a sec)", "(selfie later)": what she will send, in her words
        return _directs(inner) and (_physical(inner) or not _PERSON.search(inner))
    return _directs(inner) or (labels and _label(inner))


def stage_bracket(span: str) -> bool:
    """`span`, a whole "[...]", is a true stage direction strip_asides would cut ("[moans
    softly]"), never a label ("[heigan]", "[soft voice]") nor an item link: what
    ItemLinker.canonical keeps bracketed on a game turn for restraint to take whole."""
    return span[:1] == "[" and bool(ASIDE_RE.fullmatch(span)) and _cuttable(span, labels=False)


# a word beside a star span on its line: it is part of her sentence, emphasis ("i *do not* care",
# "that is *not my fault*", "*you know who* did it") unless its words direct
_WORD_BEFORE = re.compile(r"\w[^\n]*$")
_WORD_AFTER = re.compile(r"[^\n]*\w")


def _emphasis(text: str, start: int, end: int) -> bool:
    """The star span at [start, end) is emphasis in her sentence, not a direction. In the middle of
    it (a word on both sides on its line) unless it is one stage word ("ok *laughs* sure") or a
    physical action on him or her ("ok *hugs you* sure", "ok *bites her lip*, fine"): "i will
    *whisper the password* to you" stays. At the start or the end of her line unless its words
    direct (_directs: "*bites her lip* maybe"). Alone on its line it is a direction by its form."""
    before, after = _WORD_BEFORE.search(text, 0, start), _WORD_AFTER.match(text, end)
    inner = text[start + 1:end - 1]
    if before and after:
        words = re.findall(r"[a-z]+(?:['’][a-z]+)*", inner.casefold())
        one_stage = len(words) == 1 and words[0] in _STAGE
        # a physical verb proper ("ok *bites her lip*, fine"), never "rolls" or "runs" in her
        # sentence ("she *rolls her eyes* at me")
        on_whom = len(words) > 1 and words[0] in _PHYSICAL and words[1] in _WHOM
        return not (one_stage or on_whom)
    directs = _directs(inner) or bool(_STAR_ROLEPLAY.match(" ".join(inner.casefold().split())))
    return bool(before or after) and not directs


def _strip_once(text: str, labels: bool = True) -> str:
    raw = [m.span() for m in _RAW_LINK.finditer(text)]
    found = [m.span() for m in ASIDE_RE.finditer(_mask(text, _RAW_LINK))]
    for start, end in reversed(found):  # from the right: the text left of each stays as found
        if any(start < b and a < end for a, b in raw) or _SHOWN_LINK.search(text, start + 1, end):
            continue  # it holds an item link: never cut
        if not _cuttable(text[start:end], labels=labels):
            continue  # her own words, information, or a bracket inside: never cut
        if text[start] == "*" and _emphasis(text, start, end):
            continue  # emphasis in her sentence: "you *have to* come"
        span = _aside_cut(text, start, end)
        if span is not None:
            text = _cut(text, [span])
    return text


def _settle(step: Callable[[str], str], text: str) -> str:
    """`step` again until it changes nothing (it only deletes, so it ends)."""
    while (out := step(text)) != text:
        text = out
    return text


def strip_asides(text: str, *, labels: bool = True) -> str:
    """`text` without its stage directions, each with the spaces and marks it would leave doubled
    or dangling (_aside_cut): of the asides ASIDE_RE finds (_cuttable), a starred one that directs
    or stands alone on its line ("*bites her lip*", never her emphasis: "i *do not* care"), the
    parentheses and brackets whose words read as a direction (_directs: "(whispering)", "(leans
    in close)", "[moans softly]"), and, with `labels` (Discord and DMs: restrain passes it off on
    game turns, where a lowercase bracket may name a boss, a place or an item), a square bracket
    that is a label (_label: "[soft voice]", "[sleepy]"). Her own words stay, and any span with a
    chat token (_CHAT: "(grabbing food brb)"): a parenthesis with a person word, a digit, a question mark or
    a label's colon ("(missing you)", "(starts at 8)", "(coming with us?)"), or one that does not
    direct ("(back in a sec)", "(i think)"), and a bracket with a person word or a capital ("[i'm
    not sure you want that]") or that carries information (_INFO: "[side note: the raid is at
    8]", "[edit: 2 more]"); so does what ASIDE_RE never takes:
    item links ("[Shadowmourne]"), "<3", emoticons, a star inside a word, a one-word
    parenthesis that is no stage word ("(lol)", "(jk)"). A raw link's brackets
    ("|Hitem:..|h[Name]|h") are never read, and an aside that holds an item link stays whole.
    Typography only: every word outside the directions is kept as written."""
    return _settle(lambda t: _strip_once(t, labels), text)


# a greeting or an interjection a line may open on before calling him: "hey Name,", "omg Name,"
_GREETING = (r"(?:hey+|hi+|hello|heya|hiya|yo|oh+|omg|aw+|ok|okay|haha|lol|yes|yeah|yay|thanks"
             r"|thank\s+you|ty|morning|good\s+morning|night|good\s+night|gm|gn)")
# words a leading name before them can only be calling: "Name i missed you", never its subject
# ("Name lol pulled again" is its subject)
_AFTER_NAME = r"(?:i|i'?m|im|i'?ll|i'?d|you|u|you'?re|youre|ur|we)(?![\w'’])"
# "oh my lord, that was close": an exclamation, never calling him
_EXCLAIMS = r"(?![ \t]*oh+[ \t]+my[ \t])"
# A name in a list is one of the people the line is about, never calling him (Codex on #577):
# after a leading "Name," another name and a comma, or any word and "and" or "or" ("Name, Alice
# and Bob are coming"); before a trailing ", Name" one word after a comma or after "and"/"or"
# ("invite Alice, Bob, Name")
# (a pronoun before "and" is no list's name: "Name, you and me tonight?" calls him)
_LIST_WORDS = (r"(?:(?-i:[A-Z])[\w'’]*[ \t]*,|(?!(?:you|u|me|i|we)(?![\w'’]))[\w'’]+[ \t]+(?:and|or|&)"
               r"(?![\w'’]))")
_LIST_NEXT = r"(?![ \t]*,?[ \t]*" + _LIST_WORDS + ")"
_LIST_BEFORE = re.compile(r"(?:,|\b(?:and|or|&))[ \t]*[\w'’]+[ \t]*$", re.I)
# what may follow a trailing vocative: marks, emoji or emoticons ("<3", ":D") to its line's end,
# or a sentence's end
_TAIL = (r"(?=(?:[ \t]*(?:<3+|[:;=]-?[DPpOo3]\b|[xX]D+\b|[^\w\s,]))*[ \t]*(?:\n|\Z)"
         r"|[.!?…]+[ \t]+\S)")


def _words(phrases: Sequence[str]) -> str:
    return "|".join(r"\s+".join(re.escape(w) for w in p.split()) for p in phrases)


@lru_cache(maxsize=32)
def _vocatives(names: tuple[str, ...]) -> tuple[tuple[re.Pattern, bool], ...]:
    """The vocative forms, each with its `cut` group (what goes) and whether it is the trailing
    ", Name" form, which stays after a list's item (_LIST_BEFORE)."""
    names = tuple(sorted({n.strip() for n in names if n and len(n.strip()) >= 2}, key=len,
                         reverse=True))
    epithet = "(?:" + _words(EPITHETS) + r")(?![\w'’])"
    either = "(?:" + (_words(names) + "|" if names else "") + _words(EPITHETS) + r")(?![\w'’])"
    flags = re.I | re.M
    # "see you, Name!" / "of course, my king" / "love you, Name <3" / "ok, Name. see you"
    trailing = re.compile(r"(?P<cut>[ \t]*,[ \t]*" + either + ")" + _TAIL, flags)
    forms = (
        # "hey Name," / "hey, Name!" / "hey Name" -> "hey," / "hey!" / "hey"
        re.compile(r"^" + _EXCLAIMS + r"[ \t]*" + _GREETING + r"(?P<cut>[ \t]*,?[ \t]+" + either
                   + r")(?=[ \t]*[,!.?…]|[ \t]*(?:\n|\Z))" + _LIST_NEXT, flags),
        # "hey Name you're back" / "yes, my lord i will" -> "hey you're back" / "yes, i will"
        re.compile(r"^" + _EXCLAIMS + r"[ \t]*" + _GREETING + r"[ \t]*,?(?P<cut>[ \t]+" + either
                   + r")(?=[ \t]+" + _AFTER_NAME + ")", flags),
        # "Name, how was it" / "My king! you're back" / "Name i missed you"
        re.compile(r"^(?P<cut>[ \t]*" + either + r"(?:[ \t]*[,!]+[ \t]*|[ \t]+(?=" + _AFTER_NAME
                   + r")))(?=\S)" + _LIST_NEXT, flags),
        trailing,
        # "of course, my king, i'll be there" / "yes, my lord i will": an epithet only (a name
        # between commas may be one of a list), never one of a list ("the guild, my king, and
        # the raid") nor the subject or the object ("ok, my king is here")
        re.compile(r"(?P<cut>[ \t]*,[ \t]*" + epithet + r")(?=[ \t]*,(?![ \t]*(?:and|or|&)(?![\w'’])))",
                   flags),
        re.compile(r",(?P<cut>[ \t]*" + epithet + r")(?=[ \t]+" + _AFTER_NAME + ")", flags),
    )
    return tuple((p, p is trailing) for p in forms)


def _drop_once(patterns: Sequence[re.Pattern], text: str) -> str:
    """`text` less each pattern's `cut`, one pattern after the other, links read as words."""
    for pattern in patterns:
        masked = _mask(text, _LINK)
        text = _cut(text, [m.span("cut") for m in pattern.finditer(masked)])
    return text


def drop_vocatives(text: str, names: Sequence[str], *, keep: bool) -> str:
    """`text` without the forms that call him (vocatives): a leading "Name," or "hey Name," ("hey
    Name, how was it" -> "hey, how was it", "Name, how was it" -> "how was it", also "Name"
    before "i" or "you"), a trailing ", Name" or ", my king" before the line's end, its marks
    or a sentence's end, and a mid-line ", my king," (-> ","). `names`: his (restrain passes
    them on private lines only); EPITHETS always. A name that is the sentence's subject or
    object ("Name pulled too early", "tell Name"), a possessive and an item link stay. `keep`
    (the line's draw, KEEP_VOCATIVE_P): `text` itself."""
    if keep:
        return text
    return _settle(lambda t: _drop_vocatives_once(_vocatives(tuple(names)), t), text)


def _drop_vocatives_once(forms: Sequence[tuple[re.Pattern, bool]], text: str) -> str:
    """_drop_once over _vocatives' forms, but the trailing ", Name" after a list's item stays
    (_LIST_BEFORE)."""
    for pattern, trailing in forms:
        masked = _mask(text, _LINK)
        text = _cut(text, [m.span("cut") for m in pattern.finditer(masked)
                           if not trailing or not _LIST_BEFORE.search(masked, 0, m.start())])
    return text


_INTERJECTION = r"(?:lol|haha|ok|okay|oh|ugh|well|yeah|yea|nah|omg)"
_CONJUNCTION = r"(?:and|but|so|or|cause|cuz|because)"
_MARK_START = r"(?:^|(?<=[.!?;:…,\n]))[ \t]*"
# a clause's start: the line's or after a mark, an interjection read past ("lol honestly same")
_CLAUSE_AT = _MARK_START + r"(?:" + _INTERJECTION + r"[ \t]+)?"
# after a conjunction, a clause starts only where a subject or a determiner follows the hedge ("and
# honestly i'm proud"; "you can lie or honestly admit it" keeps it: re-review of #577)
_AFTER_CONJUNCTION = (r"(?:" + _MARK_START + _CONJUNCTION + r"[ \t]+|(?<=\band )|(?<=\bbut )"
                      r"|(?<=\bso )|(?<=\bor )|(?<=\bcause )|(?<=\bcuz )|(?<=\bbecause ))")
_SUBJECT = (r"(?=(?:i|i['’]?m|i['’]ll|i['’]ve|i['’]d|we|we['’]re|we['’]ll|you|you['’]re|u|it|it['’]s|its"
            r"|that|that['’]s|thats|this|they|they['’]re|he|he['’]s|she|she['’]s|who|what|what['’]s"
            # a determiner opens the clause's subject: "and honestly the raid was fine"
            r"|the|a|an|my|our|your|his|her|their|these|those|some|no|every|all)"
            r"(?![\w'’]))")
_HONEST = r"(?:honestly(?:\s+speaking)?|to\s+be\s+honest(?:\s+with\s+(?:you|u|ya))?)"
_COMMA_HEDGE = (r"(?P<cut>(?:" + _HONEST + r"|i\s+mean|genuinely|truthfully(?:\s+speaking)?)"
                r"[ \t]*,[ \t]*)(?=\S)")
_BARE_HEDGE = (r"(?P<cut>" + _HONEST + r"[ \t]+)(?!(?:is|was|isn'?t|wasn'?t|about|with|speaking"
               r"|regarding)(?![\w'’]))(?=[\w'’])")
# a past participle after "honestly": "it was honestly earned" means it fairly, and keeps it
_PARTICIPLE = (r"(?:[\w'’]*(?:ed|en)|won|done|made|meant|said|told|paid|built|bought|brought"
               r"|caught|taught|thought|felt|kept|left|lost|held|sold|sent|spent|gone|known|shown"
               r"|seen|got|put|set|cut|hit|let|read|run|become|come|begun|fought|dealt|drawn)(?![\w'’])")
_HEDGES = (
    # clause-initial with its comma: "honestly, that was fun", "but i mean, it was ok"
    re.compile(_CLAUSE_AT + _COMMA_HEDGE, re.I | re.M),
    re.compile(_AFTER_CONJUNCTION + _COMMA_HEDGE + _SUBJECT, re.I | re.M),
    # "honestly" and "to be honest" clause-initial with none: "honestly that was fun"; never the
    # start of a phrase that goes on ("to be honest with you about the raid", "honestly speaking")
    re.compile(_CLAUSE_AT + _BARE_HEDGE, re.I | re.M),
    re.compile(_AFTER_CONJUNCTION + _BARE_HEDGE + _SUBJECT, re.I | re.M),
    # trailing: "it was fun, honestly." / "it was fun, to be honest" / "it was fun, tbh"
    re.compile(r"(?P<cut>[ \t]*,[ \t]*(?:" + _HONEST + r"|tbh))(?![\w'’])(?![ \t]*\?)" + _TAIL, re.I | re.M),
    # an intensifier after "be" before what is no participle: "it was honestly great", "that's
    # honestly the best" (never "it was honestly earned")
    re.compile(r"(?:(?<=\bam )|(?<=\bis )|(?<=\bare )|(?<=\bwas )|(?<=\bwere )|(?<=\bbe )|(?<=\bbeen )"
               r"|(?<=['’]s )(?<!\blet['’]s )|(?<=['’]re )|(?<=['’]m )|(?<=\bthats )|(?<=\bits )|(?<=\bim )"
               r"|(?<=\byoure )|(?<=\btheyre ))(?P<cut>honestly[ \t]+)(?!" + _PARTICIPLE + r")(?=[\w'’])",
               re.I | re.M),
    # after a subject, before what she thinks or cannot do: "i honestly don't know"
    re.compile(r"(?:(?<=\bi )|(?<=\bwe )|(?<=\byou )|(?<=\bu )|(?<=\bthey )|(?<=\bhe )|(?<=\bshe ))"
               r"(?P<cut>honestly[ \t]+)(?=(?:don['’]?t|can['’]?t|think|believe)(?![\w'’]))", re.I | re.M),
)


def _drop_hedges_once(text: str) -> str:
    return _drop_once(_HEDGES, text)


def drop_hedges(text: str, *, keep: bool) -> str:
    """`text` without its filler hedges, as clause filler only (Codex on #577): a clause-initial
    "honestly,", "to be honest,", "i mean,", "genuinely," or "truthfully," (after the line's start,
    a mark or an opener: "but honestly, it was"), "honestly" or "to be honest" with no comma at a
    clause's start ("honestly that was fun"), and a trailing ", honestly", ", to be honest" or
    ", tbh" before the line's end or its marks. Never one inside a clause, after a verb or an
    object ("it was honestly great", "speak to me honestly", "i didn't answer the question
    honestly"), asking ("honestly?"), "to be honest" inside a clause ("i want you to be
    honest"), nor the hedges that carry meaning ("maybe", "i think", "kinda", "i mean it").
    `keep` (the line's draw, KEEP_HEDGE_P): `text` itself."""
    if keep:
        return text
    return _settle(_drop_hedges_once, text)


def _kept(seed: str, code: str, p: float) -> bool:
    """The line's own draw for a step (RestraintCtx.seed and the step's code): True about `p` of
    the time. Never the shared rng, so no delay draw moves (KEEP FAST)."""
    return random.Random(f"{seed}|{code}").random() < p


# The steps in order, each (its code, the step): Tasks 15-21 add theirs
STEPS: tuple[tuple[str, Callable[[str, RestraintCtx], str]], ...] = (
    ("record", lambda text, ctx: drop_unbacked_record(text, ctx.facts) if ctx.game else text),
    ("absence", lambda text, ctx: text if ctx.late else drop_false_absence(text)),
    ("asides", lambda text, ctx: strip_asides(text, labels=not ctx.game)),
    ("vocatives", lambda text, ctx: drop_vocatives(text, ctx.his_names if ctx.private else (),
                                                   keep=_kept(ctx.seed, "vocatives", KEEP_VOCATIVE_P))),
    ("hedges", lambda text, ctx: drop_hedges(text, keep=_kept(ctx.seed, "hedges", KEEP_HEDGE_P))),
)
ROUNDS = 6  # the steps run again while a round changed the line: one step's cut can bare another's


def restrain(text: str, ctx: RestraintCtx) -> str:
    """The line after each step in STEPS, round after round while one changed it ("Name, just saw
    this, sure": the vocative's cut bares the excuse); a step that would leave no letter or digit
    is skipped, so the line is never emptied. A step that changed the line is logged by its
    code alone."""
    for _ in range(ROUNDS):
        before = text
        for code, step in STEPS:
            out = step(text, ctx)
            if out != text and _SPOKEN.search(out):
                log.info("talk_restrained: step=%s", code)
                text = out
        if text == before:
            break
    return text
