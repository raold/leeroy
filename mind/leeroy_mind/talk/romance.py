"""Romance toward the human, the men's jealousy asides, the women's rivalry and unprompted
whispers.

Owner, 2026-10-30 ("romance: no brakes"): every persona is an adult, everything is consensual,
and romance is aimed only at the human's character, never between members. Nothing else is a
rule. How far a woman goes follows her attitude (persona.romance.stance: fond, drawn or lust)
and the owner's dial, or her own when he has set one for her (persona.romance.dial), on
whatever channel the conversation is on. Men read as friends: a man marked fond (a seed may
be) never gets the romance frame or a whisper weight for it. The romance stage, which P1c
moves, is narrative: it adds history and, deeper in, more intimacy, and never caps or forbids
anything. The loop guards (guards.py) still brake the volume of every line; they are not
romance rules.

The distance is the frame (variety plan, Track B): she and he know each other through the game
and live far apart, so desire reads as longing, frustration she can't act on, specific wants and
teasing that builds on what he said, never a summons or "I'm waiting". Each stage of the
long-distance arc has a passage with variants, one picked per turn, and above HEAT_FROM her
attraction shows in three steps (warm, heated, aching). None of it reproaches him.

Built-in text is non-explicit at every setting. Explicit wording comes only from the owner's
local overlays (mind-data/prompts/romance_<band>.txt) through prompts.load_prompt; a missing
romance_explicit overlay falls back to the suggestive built-in and is warned about once per
data dir."""
import itertools
import logging
import math
import random
import re
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Sequence

from leeroy_mind.discord import layout
from leeroy_mind.discord.channels import channel_id, is_discord, is_private
from leeroy_mind.human import HumanIdentity
from leeroy_mind.personas.schema import Persona
from leeroy_mind.prompts import load_prompt
from leeroy_mind.storage.rows import ROMANCE_STAGES, Relationship
from leeroy_mind.talk import circle
from leeroy_mind.talk.budget import GAP_SPREAD, HOLD_PUSH_S, DayPhase
from leeroy_mind.talk.moves import classify
from leeroy_mind.talk.pieces import text as pieces_text
from leeroy_mind.talk.raid import RaidPhase
from leeroy_mind.talk.select import pick_speakers
from leeroy_mind.talk.turns import TurnKind
from leeroy_mind.text import estimate_tokens, truncate_words
from leeroy_mind.tuning.effective import dials_of

log = logging.getLogger("leeroy_mind.romance")

# A drawn or lust woman's OPEN or CONTINUE turn becomes a FLIRT with p = min(0.9, base x
# candour) while the human is active (controller ruling, Task 16; no flirt budget, no stages).
FLIRT_BASE = {"drawn": 0.3, "lust": 0.45}
FLIRT_CAP = 0.9


def forward(p: Persona) -> float:
    """Her forward / flirty dial (tuning) as a multiplier: 1.0 as written, 0 to 2."""
    return dials_of(p).mult("forward")


# Her forward dial (tuning) at these levels and past them makes her attitude's wording the
# boldest, or the quietest, of its variants (attitude_text); in between, extraversion picks.
FORWARD_BOLD, FORWARD_QUIET = 8, 2


def flirt_chance(p: Persona, candour: float) -> float:
    """How likely a member's social turn turns into a FLIRT at the human. Fond and none women
    never flirt like this (a fond woman's warmth rides her turns to him); men are friends. Her
    forward dial (tuning) scales it, never past FLIRT_CAP."""
    if p.identity.player_gender != "female" or p.romance.stance not in FLIRT_BASE:
        return 0.0
    return min(FLIRT_CAP, FLIRT_BASE[p.romance.stance] * candour * forward(p))


Band = Literal["warm", "flirty", "suggestive", "explicit"]
BANDS: tuple[Band, ...] = ("warm", "flirty", "suggestive", "explicit")

# Where each attitude's wording starts, and how much further a deeper stage takes it. The
# dial's band is the only ceiling: nothing here lowers anything.
ATTITUDE_REACH = {"fond": 0, "drawn": 1, "lust": 3}
# Controller ruling, rehearsal 2 (the owner's "they all want him", "no brakes", dial 9): at
# this dial and above a drawn woman reaches one band further, to suggestive.
NO_BRAKES_DIAL = 9
# A woman's own dial (persona.romance.dial, the owner's setting for her alone) stands in for his
# in everything she reads and does toward him. At this one every turn of hers to him carries her
# romance (pipeline._romance) and a lust woman reads as the boldest (attitude_text).
FULL_DIAL = 10
# The long-distance arc: the stored ladder itself. A stage of the old ladder (a row the
# romance_arc migration has not mapped yet) reads its new stage's passage, by the migration's own
# mapping (an invitation is planning).
ARC_STAGES = ROMANCE_STAGES
LEGACY_STAGE = {"vulnerable": "late_nights", "invitation": "planning",
                "acknowledged": "confession"}
STAGE_DEPTH = {"none": 0, "notices": 0, "ex": 0, "banter": 1, "whispers": 1,
               "late_nights": 2, "voice": 2, "picture": 2, "confession": 2, "planning": 2,
               "weekend": 2, "after": 2, "vulnerable": 2, "invitation": 2, "acknowledged": 2}

# Templates take {name} (HumanIdentity.called) and {them}/{their} (HumanIdentity.forms).
# How forward she is within her attitude follows her extraversion (attitude_text): fifteen
# lust women were all "the most forward" (prompts I5).
ATTITUDE_TEXT = {
    "fond": {"open": ("You're fond of {name}: warm and attentive with {them}, glad when "
                      "{their} name pops up, quick to remember what was said last time.")},
    "drawn": {
        "bold": ("You're into {name} and it shows: you tease {them}, angle for {their} "
                 "attention and flirt whenever there's an opening."),
        "quiet": ("You're into {name}, a little more than you let on: you angle for {their} "
                  "attention and flirt when the moment's right."),
    },
    "lust": {
        "bold": ("You want {name} and you don't hide it: you're one of the boldest with "
                 "{them}, and you say what you'd like."),
        "open": ("You want {name}, and it shows: you flirt openly and let {them} know what "
                 "you'd like."),
        "quiet": "You want {name} more than you let on, and it slips out around {them}.",
    },
}
# What the meeting was like is left open, so she never contradicts what he says about it.
DEFER = "If {name} remembers something about the weekend differently, go with {their} version."
# One passage per stage, a variant picked per turn (stage_text), so the same text never opens
# every whisper. Each takes only {name}, {them} and {their} and is at most 40 estimated tokens.
# They say what has happened between them, never that she waits or that he should come.
STAGE_PASSAGES: dict[str, tuple[str, ...]] = {
    "none": ("",),
    "notices": (
        "Lately you've caught yourself noticing {name} more than you let on.",
        "You've started reading {name}'s lines in guild chat a little more closely than anyone "
        "else's.",
        "You perk up a little when {name} logs on, and you haven't told anyone why.",
    ),
    "banter": (
        "You and {name} have a running back-and-forth going in guild chat, and you like showing "
        "off for {them}.",
        "You and {name} tease each other in front of everyone, and you both play to the "
        "audience.",
        "Flirting with {name} in guild chat has become a habit, and you play it up when the "
        "guild is watching.",
    ),
    "whispers": (
        "You and {name} whisper each other privately now and then, things you'd never type in "
        "guild.",
        "Your whispers with {name} have their own tone, looser and more honest than guild chat.",
        "A lot of what you say to {name} goes by whisper now, where nobody else is reading.",
    ),
    "late_nights": (
        "You and {name} have started staying up after raids, talking about life outside the "
        "game.",
        "You've told {name} things you don't tell the guild, on late nights after the raid ends.",
        "Your late talks with {name} have gone past the game: work, home, what keeps you up at "
        "night.",
    ),
    "voice": (
        "You love hearing {name}'s voice on Vent late at night, just the two of you.",
        "You've gotten a little hooked on {name}'s voice on Vent, and you hear it when you read "
        "{their} lines.",
        "A quiet Vent channel late at night with {name} has become your favourite place to be.",
    ),
    "picture": (
        "You sent {name} a picture of yourself not long ago, just for {them}, and you're still a "
        "little giddy about it.",
        "Now {name} knows what you look like: you sent {them} a picture, and you liked sending "
        "it.",
    ),
    "confession": (
        "You've told {name} what this is for you, more than a guild flirt, and you meant every "
        "word.",
        "It's out now: {name} knows you have real feelings for {them}, and saying it was a "
        "relief.",
        "You've stopped pretending with {name}: this is real for you, and you've said so.",
    ),
    "planning": (
        "Meeting {name} for real has stopped being a joke to you: the money, the time off, the "
        "nerves.",
        "You keep daydreaming about meeting {name} in person: what you'd wear, what you'd say "
        "first.",
        "A real trip to meet {name} is on your mind, half excited and half nervous, full of "
        "what-ifs.",
    ),
    "weekend": (
        f"You're just back from meeting {{name}} in person and keep replaying it. {DEFER}",
        f"The weekend with {{name}} really happened, and you're still floating. {DEFER}",
    ),
    "after": (
        f"You've met {{name}} in person now, and you miss {{them}} more than before. {DEFER}",
        f"That weekend left you and {{name}} with inside jokes nobody else gets. {DEFER}",
        f"You and {{name}} are together now, and the guild knows it. {DEFER}",
    ),
    "ex": (
        "You and {name} had something once and it ended. There's history, and no hard feelings.",
        "What you and {name} had is over now. You keep it friendly, with a soft spot you don't "
        "make a fuss about.",
    ),
}
# Whisper scope: these stages' passages are said only in a whisper or DM to him (stage_text's
# `private`). On every other channel she reads one of these, which keeps them there.
PRIVATE_GUARD = ("What you share in whispers stays there: in public it shows only in how you "
                 "tease {them}.")
PUBLIC_PASSAGES: dict[str, tuple[str, ...]] = {
    "late_nights": (
        f"You and {{name}} have gotten easy with each other. {PRIVATE_GUARD}",
        f"You and {{name}} have a lot going on these days. {PRIVATE_GUARD}",
    ),
    "picture": (
        f"There's a new spark in how you flirt with {{name}}. {PRIVATE_GUARD}",
        f"You've got a little grin saved up for {{name}} lately. {PRIVATE_GUARD}",
    ),
    "confession": (
        f"{{name}} matters to you more than you'd say in public. {PRIVATE_GUARD}",
        f"You and {{name}} are closer than you let on. {PRIVATE_GUARD}",
    ),
}
# Drawn and lust women start at "notices" (seed_relationships) but are past just noticing him.
INTO_HIM_ALREADY = "You've had your eye on {name} for a while."
# The distance is the frame (spec call 3: it comes after his overlay), at most 45 estimated
# tokens each. The planning stage's frame names the trip as the real meeting and leaves where
# and when to the plan. Both take {them}. What he just said is the turn's own instruction's
# to say, and what is happening SPECIFIC's, so the frame says neither.
DISTANCE = ("You two live far apart and meet only in game: don't ask {them} to come over, don't "
            "say you're waiting. Bring want, longing, a tease.")
DISTANCE_PLAN = ("You two live far apart and meet only in game. A trip is the real meeting: "
                 "don't ask {them} to come over, don't say you're waiting or invent where or when. "
                 "Bring want, longing.")
# What you two did lately, for a whisper or DM to him only (romance_instruction's `scene`, a few
# notes, newest first). Second person; {they}/{them}/{their} are his forms. Keys are
# his_<move> and her_<move> for A1's move names; a summons has no note, so it is never said back.
# His moves come from his_moves: "need you to" asks for something, so it is no declaration there.
SCENE_HEAD = "Between you two lately:"
SCENE_MAX = 3
NOTE_TEXT: dict[str, str] = {
    "his_question": "{they} asked about you",
    "his_declare": "{they} said {they} wanted you",
    "his_compliment": "{they} complimented you",
    "his_gift": "{they} sent you something",
    "his_petname": "{they} gave you a pet name",
    "her_declare": "you told {them} how you feel",
    "her_tease": "you teased {them}",
    "her_question": "you asked {them} something personal",
    "her_callback": "you brought back something {they} said before",
    "her_compliment": "you complimented {them}",
    "her_plan": "you talked about meeting someday",
}
# Longing that has gone quiet, wistful or a little hurt, never nagging; time offline is never
# held against him. For a whisper or DM to him only.
COOLING_TEXT: tuple[str, ...] = (
    "Things between you and {name} have gone a little quiet lately; it makes you wistful, "
    "and you keep it light.",
    "The spark with {name} has cooled a bit, and it stings softly; you're easy about it and "
    "glad for any line from {them}.",
    "You miss how easy it was with {name}, and you don't make a thing of it.",
)
# A scan over every built-in romance string keeps reproach and summons out of them.
REPROACH_RE = re.compile(
    r"\b(you never|you always|where (were|are) you|why (didn'?t|don'?t|won'?t) you|you forgot"
    r"|ignor(e|es|ing) me|you don'?t care|left me|stood me up|i'?m (still )?waiting"
    r"|waiting for you|come over|get over here|hurry( up)?|find me)\b", re.IGNORECASE)
# Her attraction inside the top band (60 to 100 used to read the same): longing, never reproach.
HEAT_FROM = 60
HEAT_HEATED, HEAT_ACHING = 75, 90
HEAT_TEXT: dict[str, tuple[str, ...]] = {
    "warm": (
        "{name} has been on your mind a lot lately, and it shows in how you answer {them}.",
        "You light up a little whenever {name} types something, and you don't mind if it shows.",
    ),
    "heated": (
        "It's getting harder to keep it light with {name}, and you've stopped trying very hard.",
        "Wanting {name} from this far away is its own kind of frustrating, and it makes you "
        "bolder.",
    ),
    "aching": (
        "You're aching for {name} now: every line from {them} lands hard, and the miles between "
        "you feel long.",
        "You miss {name} like it's a physical thing, and you'd give a lot just to be in the same "
        "room as {them}.",
    ),
}
STYLE_TEXT = {
    "bold": "Your way: you make the first move and say what you mean.",
    "shy": "Your way: it slips out sideways, then you laugh it off or change the subject.",
    "earnest": "Your way: plain and sincere, no games.",
    "theatrical": ("Your way: big and dramatic, played up like there's an audience, half joke "
                   "and all meant."),
    "guarded": "Your way: dry and understated, a remark that lands a beat too warm.",
    "competitive": ("Your way: {their} attention is something to win, especially when other "
                    "women are after it."),
}
# A woman with no style of her own gets one from her humour, the same every time (prompts I5).
HUMOUR_STYLE = {
    "dry": STYLE_TEXT["guarded"],
    "teasing": "Your way: you tease {them} and watch for a bite.",
    "absurd": STYLE_TEXT["theatrical"],
    "self-deprecating": "Your way: you flirt by putting yourself down and hoping {name} argues.",
    "puns": "Your way: puns and double meanings, the worse the better.",
    "dark": "Your way: deadpan and a little dark, and you mean it.",
}
OVERLAY_CAP_TOKENS = 200  # an overlay's band text, capped on its own (prompts lens, minor 6)
# At the explicit band in a whisper to him the owner's whisper overlay is read too, and goes
# after the turn's own instruction, the last thing she reads (rehearsal 2, judge C 2: the
# overlay only permitted, mid-paragraph, and "one short line" came last).
WHISPER_OVERLAY = "romance_explicit_whisper"
# Every overlay a romance prompt reads, with the cap it is cut to (the doctor reports them).
OVERLAY_CAPS = {**{f"romance_{b}": OVERLAY_CAP_TOKENS for b in BANDS},
                WHISPER_OVERLAY: OVERLAY_CAP_TOKENS}
BUILTIN_ROMANCE: dict[str, str] = {
    "warm": "Keep the wording warm: a kind word, an in-joke, real interest.",
    "flirty": ("Flirty wording is fine: playful teasing, a compliment with a wink, a little "
               "tension."),
    "suggestive": ("Suggestive wording is fine: innuendo, double meanings, a hint of what you'd "
                   "like, nothing graphic."),
}
BUILTIN_ROMANCE["explicit"] = BUILTIN_ROMANCE["suggestive"]  # the real thing is an overlay
SPECIFIC = ("Hook it on what's actually happening (the pull, the loot, the hour), never a "
            "canned line.")
# The frame, worded as one and read mid-block, not as a line to say back (prompts I5).
INVARIANTS = "It's only ever with {name}, two adults, and only what you both want."
_AUDIENCE = {"guild": "whole guild", "officer": "officers", "party": "party", "raid": "raid",
             "say": "people standing nearby"}
_LATE = frozenset({DayPhase.LATE, DayPhase.DEAD})

# [romance] realism (owner's sandbox audit, 2026-11-16: her romance DMs read as a bot, 60-100
# words to his 10-20, every beat a flirt, his question dodged). Her romance text says she stays
# herself and answers him first, and takes it further only when his own line does (his_heat):
# on any other line it leaves out what pushed every reply to escalate (her heat, the stage's
# passage, her own recent moves, the rival, "Bring want, longing, a tease" and the game hook).
# The band's wording (the owner's overlay) and every frame stay.
REALISM_LEAD = ("You're still yourself with {name}, as with any close friend: answer what {they} "
                "just said first, in your own words, and talk about your day and your life as "
                "much as about {them}. Flirt back to {their} flirting, and go further only where "
                "{their} lines lead.")
DISTANCE_REAL = ("You two live far apart and meet only in game: don't ask {them} to come over, "
                 "don't say you're waiting.")
DISTANCE_PLAN_REAL = ("You two live far apart and meet only in game. A trip is the real meeting: "
                      "don't ask {them} to come over, don't say you're waiting or invent where or "
                      "when.")
# His line turns it up (realism): a flirt (filters.flirty), a declaration, compliment or pet
# name of his (his_moves), or desire and sex in his own words.
_HEAT_MOVES = frozenset({"declare", "compliment", "petname"})
_HIS_HEAT_RE = re.compile(
    r"\b(?:lover|sexy|horny|naked|nude|sex\w*|fuck\w*|dick|cock|cum|wet|lick\w*|suck\w*"
    r"|kiss\w*|in bed|bed with|touch(?:ing)? (?:you|u|me)|turn(?:s|ed|ing)? (?:me|you|u) on"
    r"|(?:talk|talking) dirty|dirty talk|(?:i'?m|im|so|rock) hard|hard as"
    r"|(?:thinking|think|dreaming|dream) (?:about|of) (?:you|u)|can'?t stop thinking"
    r"|miss (?:you|u)|wish (?:you|u) were here)\b",
    re.IGNORECASE)


def his_heat(text: str) -> bool:
    """His line turns it up ([romance] realism): a flirt, a declaration, compliment or pet name,
    or desire in his own words. Her heat and the stage's passage are said only then."""
    from leeroy_mind.talk.filters import flirty
    return bool(text) and bool(flirty(text) or his_moves(text) & _HEAT_MOVES
                               or _HIS_HEAT_RE.search(text))


def audience_text(channel: str) -> str:
    """Who reads her line, for the romance text: a whisper or a Discord DM is the two of them
    (discord.channels.is_private); a voice room is heard by the people in it; a Discord channel
    is read by the guild members in it (an officers' channel: the officers); a game channel by
    its people (_AUDIENCE)."""
    if is_private(channel):
        return ("It's a private whisper, just the two of you." if channel == "whisper"
                else "It's a private message, just the two of you.")
    if channel.startswith("voice:"):
        return "The people in the room can hear you, so play to the room."
    if is_discord(channel):
        ch = layout.channel(channel_id(channel))
        if ch is None:
            return "The people in this Discord channel can read it, so play to the room."
        who = "officers" if ch.officers_only else "guild members"
        return f"The {who} in #{ch.name} on the guild's Discord can read it, so play to the room."
    return f"The {_AUDIENCE.get(channel, 'everyone around')} can read it, so play to the room."


VARIANT_SEP = "---"  # a line of just this splits an overlay into variants
_warned: set[str] = set()


def band(dial: int) -> Band:
    """The owner's dial (1 milquetoast .. 10 filth) as the ceiling of the wording."""
    if dial <= 3:
        return "warm"
    if dial <= 6:
        return "flirty"
    if dial <= 8:
        return "suggestive"
    return "explicit"


def own_dial(p: Persona) -> int | None:
    """The dial she has of her own (persona.romance.dial), if it counts: only a woman with an
    attitude toward him (fond, drawn or lust) has one."""
    if p.romance.dial is None or not _is_woman(p) or p.romance.stance not in ATTITUDE_REACH:
        return None
    return p.romance.dial


def dial_for(p: Persona, dial: int) -> int:
    """The dial that governs her turns toward him: her own when she has one, else `dial`, the
    owner's (mind.toml)."""
    own = own_dial(p)
    return dial if own is None else own


def effective_band(stance: str, stage: str, dial: int) -> Band | None:
    """How far the wording goes: the attitude's reach (a drawn woman's one band further from
    NO_BRAKES_DIAL) plus the stage's depth, up to the dial's band. None for stance "none". A
    deeper stage only ever raises it."""
    reach = ATTITUDE_REACH.get(stance)
    if reach is None:
        return None
    if stance == "drawn" and dial >= NO_BRAKES_DIAL:
        reach += 1
    return BANDS[min(BANDS.index(band(dial)), reach + STAGE_DEPTH.get(stage, 0))]


# With [heat] on (leeroy_mind.heat) the wording has one tier more: frank, between suggestive and
# explicit. Her own place on the ladder is still her attitude's reach plus her stage's depth (a
# reach of 3 is the top, explicit); the heat's tier is the ceiling over it.
HEAT_BANDS = ("warm", "flirty", "suggestive", "frank", "explicit")
# [talk] wow_topic (talk/wowtopic.py): on a game channel others read her wording goes no further
# than this, whatever her band (the re-measure, 2026-11-24: the explicit band's words in /raid)
PUBLIC_BAND = "flirty"


def public_band(b: str | None) -> str | None:
    """`b` (a band or a heat tier) no further than PUBLIC_BAND."""
    if b is None or b not in HEAT_BANDS:
        return b
    return b if HEAT_BANDS.index(b) <= HEAT_BANDS.index(PUBLIC_BAND) else PUBLIC_BAND


def heat_band(stance: str, stage: str, hr) -> str | None:
    """effective_band under heat: `hr` is the member's heat.Resolved for this turn. None for
    stance "none" and at the tier "none" (heat 0: no romance wording at all). At heat 9 it is
    effective_band at dial 9, and at every tier but frank it is effective_band at the tier's
    own dial."""
    reach = ATTITUDE_REACH.get(stance)
    if reach is None or hr.tier not in HEAT_BANDS:
        return None
    if stance == "drawn" and hr.dial >= NO_BRAKES_DIAL:
        reach += 1
    pos = min(len(BANDS) - 1, reach + STAGE_DEPTH.get(stage, 0))
    pos = len(HEAT_BANDS) - 1 if pos == len(BANDS) - 1 else pos
    return HEAT_BANDS[min(pos, HEAT_BANDS.index(hr.tier))]


def turn_band(p: Persona, rel: Relationship | None, dial: int, hr=None) -> str | None:
    """How far her wording goes on this turn: effective_band at her dial, or under heat (`hr`,
    which then stands in for every dial) heat_band."""
    stage = rel.romance_stage if rel is not None else "none"
    if hr is not None:
        return heat_band(p.romance.stance, stage, hr)
    return effective_band(p.romance.stance, stage, dial_for(p, dial))


def explicit_whisper(p: Persona, rel: Relationship | None, *, dial: int, channel: str,
                     hr=None) -> bool:
    """Her romance in a whisper to him is at the explicit band: the whisper overlay is read,
    and her reply may run to a line or two. `dial` is the owner's; her own replaces it; `hr`
    (heat) replaces both."""
    if channel != "whisper" or not _is_woman(p):
        return False
    return turn_band(p, rel, dial, hr) == "explicit"


def whisper_tail(p: Persona, rel: Relationship | None, *, dial: int, channel: str,
                 data_dir: Path, forms: tuple[str, str, str],
                 rng: random.Random | None = None, realism: bool = False, hr=None) -> str:
    """The owner's whisper overlay (mind-data/prompts/romance_explicit_whisper.txt; one of
    its variants, the first without `rng`), capped like the band overlays, then the stage's
    distance frame filled with his `forms` (HumanIdentity.forms), for a whisper to him at the
    explicit band; "" otherwise or when there is no overlay (the band as before). The pipeline
    puts it after the turn's instruction; romance_instruction then leaves the frame out
    (`tail_follows`), so it is said once, after his overlay. `realism`: the realism frame
    (distance_text). Under heat (`hr`) the tier's own tail is read (heat.overlays.tail_variants:
    the explicit tier's as before, the frank tier's heat/frank_whisper.txt)."""
    if hr is not None:
        if channel != "whisper" or not _is_woman(p):
            return ""
        from leeroy_mind.heat import overlays
        variant = _pick(overlays.tail_variants(turn_band(p, rel, dial, hr) or "", data_dir), rng)
    elif not explicit_whisper(p, rel, dial=dial, channel=channel):
        return ""
    else:
        variant = _pick(overlay_variants(WHISPER_OVERLAY, data_dir), rng)
    if not variant:
        return ""
    they, them, their = forms
    stage = rel.romance_stage if rel is not None else "none"
    frame = distance_text(stage, realism=realism)
    return f"{variant} {frame.format(they=they, them=them, their=their)}"


def dm_explicit(p: Persona, rel: Relationship | None, *, dial: int, channel: str,
                data_dir: Path, hr=None) -> bool:
    """A Discord DM with him at the explicit band, with the owner's romance_explicit overlay to
    read there: his explicit overlay in a DM, as whisper_tail's is in a whisper (PM log D13,
    the review-340 S1 ruling: the brakes intent.TAIL_OFF lists are off under either). `dial` is
    the owner's; her own replaces it."""
    if not is_private(channel) or channel == "whisper" or not _is_woman(p):
        return False
    if turn_band(p, rel, dial, hr) != "explicit":
        return False
    if hr is not None:
        from leeroy_mind.heat import overlays
        return overlays.has_explicit(data_dir)
    return bool(overlay_variants("romance_explicit", data_dir))


def passage_key(stage: str) -> str:
    """The arc stage whose passage a stored stage reads: an old ladder's name maps to its new
    one (LEGACY_STAGE), any other is itself."""
    return LEGACY_STAGE.get(stage, stage)


def stage_text(stance: str, stage: str, rng: random.Random | None = None, *,
               private: bool = False) -> str:
    """The stage's passage for this attitude, one of its variants (the first without `rng`), a
    template taking {name}, {them} and {their}; "" for none or an unknown stage. `private`: a
    whisper to him. Without it a stage whose passage is for whispers only (late nights, the
    picture, the confession) reads its PUBLIC_PASSAGES one."""
    if stage == "notices" and stance in ("drawn", "lust"):
        return INTO_HIM_ALREADY
    key = passage_key(stage)
    variants = (PUBLIC_PASSAGES[key] if not private and key in PUBLIC_PASSAGES
                else STAGE_PASSAGES.get(key, ("",)))
    return _pick(variants, rng) or ""


def distance_text(stage: str, *, realism: bool = False) -> str:
    """The distance frame for this stage (a template taking {them}): the planning stage's frame
    names the trip as the one real meeting. `realism` ([romance] realism): the frame without
    what it told her to bring every time."""
    plan = passage_key(stage) == "planning"
    if realism:
        return DISTANCE_PLAN_REAL if plan else DISTANCE_REAL
    return DISTANCE_PLAN if plan else DISTANCE


def heat_step(attraction: float) -> str | None:
    """How her attraction shows inside the top band: None under HEAT_FROM, then warm, heated
    and aching."""
    if attraction < HEAT_FROM:
        return None
    if attraction < HEAT_HEATED:
        return "warm"
    return "heated" if attraction < HEAT_ACHING else "aching"


def heat_text(stance: str, stage: str, rel: Relationship | None,
              rng: random.Random | None = None) -> str:
    """Her heat step's line (a variant), or "" under the band, without a row, for a stance
    other than drawn or lust (a fond woman's warmth is her attitude's), or for an ex: an ex is
    history, so a high score never reads as pining there."""
    step = heat_step(rel.attraction) if rel is not None else None
    if step is None or stance not in ("drawn", "lust") or passage_key(stage) == "ex":
        return ""
    return _pick(HEAT_TEXT[step], rng) or ""


def scene_notes(her: frozenset[str], his: frozenset[str]) -> list[tuple[str, str]]:
    """(kind, note) for the moves of the lately line: his moves, then hers, in NOTE_TEXT's
    order; a move without a note (a summons) gives none. The note is a template over
    {they}/{them}/{their}."""
    return [(k, t) for k, t in NOTE_TEXT.items()
            if (k[4:] in his if k.startswith("his_") else k[4:] in her)]


# An ask, not a declaration ("i need you to heal"): his_moves reads no declaration into it.
ASK_RE = re.compile(r"\bneed (you|u) to\b", re.IGNORECASE)


def his_moves(text: str) -> frozenset[str]:
    """His moves in a line of his, for her scene notes (talk.moves.classify, left as it is for
    its other users): a declaration counts only from the line without its asks (ASK_RE)."""
    moves = classify(text)
    if "declare" in moves and ASK_RE.search(text) and "declare" not in classify(
            ASK_RE.sub(" ", text)):
        moves -= {"declare"}
    return moves


def rival_text(rival: str, forms: tuple[str, str, str]) -> str:
    """The rival line (another guild member, a woman): it stings and aims at her, never at him.
    A template over {name}; the rival's own name is escaped for format()."""
    her_name = rival.replace("{", "{{").replace("}", "}}")
    return (f"{her_name} has been getting closer to {{name}}, and it stings: you'd like to "
            f"outshine her. It's her you're up against, never {forms[1]}.")


def _is_woman(p: Persona) -> bool:
    return p.identity.player_gender == "female"


def _capped(text: str, name: str, data_dir: Path) -> str:
    """An overlay over OVERLAY_CAP_TOKENS keeps its start; the cut is warned about once per
    overlay and data dir, without the text."""
    if estimate_tokens(text) <= OVERLAY_CAP_TOKENS:
        return text
    key = f"cap:{name}:{Path(data_dir).resolve()}"
    if key not in _warned:
        _warned.add(key)
        log.warning("the %s overlay is capped at %d estimated tokens (it has %d)", name,
                    OVERLAY_CAP_TOKENS, estimate_tokens(text))
    return truncate_words(text, OVERLAY_CAP_TOKENS * 4)


def split_variants(text: str) -> tuple[str, ...]:
    """An overlay's text split on the lines that are exactly `---`; blank blocks dropped."""
    blocks, cur = [], []
    for line in text.splitlines():
        if line.strip() == VARIANT_SEP:
            blocks.append("\n".join(cur))
            cur = []
        else:
            cur.append(line)
    blocks.append("\n".join(cur))
    return tuple(b.strip() for b in blocks if b.strip())


def overlay_variants(name: str, data_dir: Path) -> tuple[str, ...]:
    """mind-data/prompts/<name>.txt as its variants, each capped on its own; () when there is
    no file or it is blank. One block reads as the whole overlay always did."""
    text = load_prompt(name, data_dir, "")
    return tuple(_capped(v, name, data_dir) for v in split_variants(text)) if text else ()


def _pick(variants: tuple[str, ...], rng: random.Random | None) -> str | None:
    if not variants:
        return None
    return variants[0] if rng is None or len(variants) == 1 else rng.choice(variants)


def _band_text(b: Band, data_dir: Path, rng: random.Random | None = None) -> str:
    from leeroy_mind.prompts import note_template
    if b != "explicit":
        text = _pick(overlay_variants(f"romance_{b}", data_dir), rng) or BUILTIN_ROMANCE[b]
        note_template("talk.romance."+b,text)
        return text
    text = _pick(overlay_variants("romance_explicit", data_dir), rng)
    if text:
        note_template("talk.romance.explicit",text)
        return text
    key = str(Path(data_dir).resolve())
    if key not in _warned:
        _warned.add(key)
        log.warning("no romance_explicit overlay in %s: the explicit band uses the built-in "
                    "suggestive wording", Path(data_dir) / "prompts")
    note_template("talk.romance.explicit",BUILTIN_ROMANCE["explicit"])
    return BUILTIN_ROMANCE["explicit"]


def attitude_text(p: Persona, full: bool | None = None) -> str:
    """Her attitude's line, as forward as her extraversion: lust bold from 7 (or at her own
    dial 10), quiet to 3, open between; drawn bold from 6. `full`: under heat, whether her heat
    is the top one (it stands in for her own dial 10)."""
    full = own_dial(p) == FULL_DIAL if full is None else full
    variants = ATTITUDE_TEXT[p.romance.stance]
    ext = p.big_five.extraversion.score
    level = dials_of(p).values.get("forward")
    if level is not None and p.romance.stance in ("drawn", "lust") and (
            level >= FORWARD_BOLD or level <= FORWARD_QUIET):
        return variants["bold" if level >= FORWARD_BOLD else "quiet"]
    if p.romance.stance == "lust":
        key = ("bold" if ext >= 7 or full
               else "quiet" if ext <= 3 else "open")
    elif p.romance.stance == "drawn":
        key = "bold" if ext >= 6 else "quiet"
    else:
        key = "open"
    return variants[key]


def style_text(p: Persona) -> str:
    """Her way: her own style, or one her humour gives her (HUMOUR_STYLE)."""
    if p.romance.style:
        return STYLE_TEXT.get(p.romance.style, "")
    return HUMOUR_STYLE.get(p.humour, "")


def _fill(template: str, fill: dict[str, str]) -> str:
    """A stored note or arc line with only its pronoun and name slots filled, so a brace in
    someone's words never breaks the format."""
    for k, v in fill.items():
        template = template.replace("{" + k + "}", v)
    return template


def _slots(scene: Sequence[str], arc_lines: Sequence[str], rival: str, cooling: bool,
           fill: dict[str, str], human: HumanIdentity, rng: random.Random | None) -> list[str]:
    out = []
    notes = [_fill(n, fill) for n in scene if n][:SCENE_MAX]
    if notes:
        out.append(f"{SCENE_HEAD} {'; '.join(notes)}.")
    out += [_fill(a, fill) for a in arc_lines if a]
    if rival:
        out.append(rival_text(rival, human.forms).format(**fill))
    if cooling:
        out.append(_pick(COOLING_TEXT, rng).format(**fill))
    return out


def romance_instruction(p: Persona, rel: Relationship | None, *, dial: int, channel: str,
                        addressee_is_human: bool, phase: DayPhase, human: HumanIdentity,
                        data_dir: Path, rng: random.Random | None = None,
                        tail_follows: bool = False, scene: Sequence[str] = (),
                        arc_lines: Sequence[str] = (), rival: str = "",
                        cooling: bool = False, realism: bool = False,
                        heat: bool = False, hr=None, public_cap: bool = False) -> str | None:
    """The romance text for a turn by `p` (rel is p's relationship to the human), or None
    when p is a man, has no attitude toward him or is not talking to him. The human is named
    by human.called with his pronouns from human.forms; his real name never appears here. A
    Discord DM is private exactly as a whisper is (discord.channels.is_private); a Discord
    channel is public. In order: her attitude, her way, the stage's passage (a whisper-only
    stage's public one on any channel but a private one), her heat (rel.attraction, drawn and
    lust only), the band's wording,
    the distance frame, the frame (INVARIANTS), the channel and the hour, and the hook on
    what's happening last. `rng` picks the variants (the first of each without it);
    `tail_follows`: the whisper tail says the distance frame after his overlay, so it is left
    out here. The pipeline puts it before the turn's own instruction, so the model reads that
    last. After the heat line, for a whisper or DM to him only (whisper scope; any other
    channel leaves them out even if passed): SCENE_HEAD and at most SCENE_MAX `scene` notes, the
    `arc_lines`, the rival's line and a cooling variant. `dial` is the owner's; the band
    follows her own when she has one.

    `realism` ([romance] realism): the stage's passage and her heat only when `heat` (his line
    turns it up: his_heat), no scene notes and no rival line, the distance frame without what it
    told her to bring, and REALISM_LEAD in place of SPECIFIC, last. Her attitude, her way, the
    band's wording, her arc's lines, cooling, the frame, the audience and the hour stay.

    `hr` ([heat] on): her heat.Resolved for this turn. It stands in for every dial: the wording
    is its tier's (heat_band; the owner's words through heat.overlays, by the channel), and at
    the tier "none" there is no romance text at all (None).

    `public_cap` ([talk] wow_topic, a game channel others read: the pipeline's _romance): the
    band's wording no further than PUBLIC_BAND, never on a private channel."""
    stance = p.romance.stance
    if not addressee_is_human or stance not in ATTITUDE_REACH or not _is_woman(p):
        return None
    stage = rel.romance_stage if rel is not None else "none"
    tier = None
    capped = public_cap and not is_private(channel)
    if hr is not None:
        tier = heat_band(stance, stage, hr)
        if tier is None:
            return None
        if capped:
            tier = public_band(tier)
    dial = dial_for(p, dial) if hr is None else hr.dial
    they, them, their = human.forms
    fill = dict(name=human.called, they=they, them=them, their=their)
    private = is_private(channel)
    warm = heat or not realism
    parts = [
        attitude_text(p, None if hr is None else hr.heat >= FULL_DIAL),
        style_text(p),
        stage_text(stance, stage, rng, private=private) if warm else "",
        heat_text(stance, stage, rel, rng) if warm else "",
    ]
    rest = [
        "" if tail_follows else distance_text(stage, realism=realism),
        INVARIANTS,
        audience_text(channel),
        "It's late, and late-night talk runs warmer." if phase in _LATE else "",
        (pieces_text("romance_lead", REALISM_LEAD) if realism
         else pieces_text("romance_hook", SPECIFIC)),
    ]
    head = " ".join(x.format(**fill) for x in parts if x)
    if private:
        slots = (_slots((), arc_lines, "", cooling, fill, human, rng) if realism
                 else _slots(scene, arc_lines, rival, cooling, fill, human, rng))
        head = " ".join(x for x in (head, *slots) if x)
    tail = " ".join(x.format(**fill) for x in rest if x)
    if hr is not None:
        from leeroy_mind.heat import live as heat_live
        from leeroy_mind.heat import overlays
        hl = heat_live.current()
        wording = overlays.band_text(tier, data_dir, rng, private=private,
                                     public_cap=hl is not None and hl.config.public_cap)
        return f"{head} {wording} {tail}"
    b = effective_band(stance, stage, dial)
    return f"{head} {_band_text(public_band(b) if capped else b, data_dir, rng)} {tail}"


# -- the men's jealousy asides ---------------------------------------------------------------

Trigger = Literal["public_flirt", "loot_cheer"]  # what reactions.py sets off
MODE_WEIGHTS = {"play_by_play": 1.2, "teaser": 1.0, "grumbler": 1.0, "sulker": 1.0,
                "good_sport": 0.5}
DEFUSE_P = 0.5
HOUR_S = 3600.0
_SOUR = frozenset({"sulker", "grumbler"})
_HOLD = frozenset({RaidPhase.COMBAT, RaidPhase.WIPE_SILENCE, RaidPhase.WIPE_DEBRIEF})

# Templates take {woman}, {name}, {they}, {them}, {their} and, for "defuse", {sulker}.
TRIGGER_TEXT = {
    "public_flirt": "{woman} is flirting with {name} in chat.",
    "loot_cheer": "{woman} is cheering {name}'s loot like it dropped for her.",
}
ASIDE_INSTRUCTIONS = {
    "play_by_play": "Call it like a sports commentator, one dry line of play-by-play.",
    "teaser": "Tease {woman} about it, or rib {name} for being the guild's heartthrob.",
    "grumbler": "Grumble, half joking, that nobody ever carries on like that over you.",
    "sulker": "Sulk a little about it, one short sigh of a line, then let it go.",
    "good_sport": "Laugh it off like a good sport, maybe with a wink at {name}.",
    "defuse": ("{sulker} just got sour about it. Lighten things up with a quick joke that's "
               "friendly to everyone."),
}
# Envy is the sour and teasing modes' (prompts lens, minor 2); every aside is banter, and the
# man never flirts himself (privacy lens, minor 6).
ENVIOUS = frozenset({"sulker", "grumbler", "teaser"})
ASIDE_RULE = {"envious": "You're a bit envious of the attention {name} gets, but it's banter: "
                         "never cruel.",
              "plain": "It's banter: never cruel."}
NO_FLIRT = "You never flirt with her or anyone else yourself."


@dataclass(frozen=True, slots=True)
class AsidePlan:
    """counted: it holds a place in the hour (a defuse doesn't); n identifies it there."""
    speaker: int
    instruction: str
    kind: TurnKind = TurnKind.ASIDE
    counted: bool = True
    n: int = 0


class JealousyAsides:
    """The men's envy of the attention the human gets, as short asides. At jealousy j (the
    owner's [romance] jealousy, 0-10) at most round(2j/5) asides start in any rolling hour,
    each trigger starts one with p = min(0.9, j/10), never in a fight or a wipe, and the
    speaker is drawn by jealousy mode (MODE_WEIGHTS). After a sour one (sulker, grumbler) a
    good sport may defuse it (DEFUSE_P); a defuse is not counted against the hour. An aside
    holds its place in the hour from its plan; one that is never said is release()d (final
    fix wave), so only the asides said count."""

    def __init__(self, rng: random.Random, *, jealousy: int, human: HumanIdentity | None = None):
        self._rng = rng
        self._human = human or HumanIdentity(0, "", "", "", False)
        self._started: dict[int, float] = {}  # AsidePlan.n -> when it was planned
        self._n = itertools.count(1)
        self.set_jealousy(jealousy)

    def set_jealousy(self, j: int) -> None:
        self.jealousy = j
        self.per_hour = round(2 * j / 5)
        self.p = min(0.9, 0.5 * j / 5)

    def set_human(self, human: HumanIdentity) -> None:
        """A changed name or pronouns: later asides use them; the hour's count stays."""
        self._human = human

    def _text(self, key: str, trigger: str, woman: Persona, sulker: str = "") -> str:
        they, them, their = self._human.forms
        fill = dict(woman=woman.character_name, name=self._human.called, they=they, them=them,
                    their=their, sulker=sulker)
        rule = ASIDE_RULE["envious" if key in ENVIOUS else "plain"]
        return " ".join(t.format(**fill) for t in (TRIGGER_TEXT[trigger],
                                                   ASIDE_INSTRUCTIONS[key], rule, NO_FLIRT))

    def on_trigger(self, trigger: Trigger, woman: Persona, now: float, raid: RaidPhase,
                   men: dict[int, Persona]) -> list[AsidePlan]:
        """`woman` is the one who flirted, cheered or asked after him; `men` are the members
        who may answer (online, not AFK), keyed by guid. She is never one of the speakers."""
        if trigger not in TRIGGER_TEXT:
            raise ValueError(f"unknown aside trigger {trigger!r}")
        if self.per_hour <= 0 or raid in _HOLD:
            return []
        self._started = {n: t for n, t in self._started.items() if now - t < HOUR_S}
        if len(self._started) >= self.per_hour:
            return []
        pool = {g: MODE_WEIGHTS[m.romance.jealousy_mode] * dials_of(m).mult("jealousy")
                for g, m in sorted(men.items())
                if g != woman.guid and m.romance.jealousy_mode in MODE_WEIGHTS}
        pool = {g: w for g, w in pool.items() if w > 0}  # a man at jealousy 0 never reacts
        if not pool or self._rng.random() >= self.p:
            return []
        speaker = pick_speakers(pool, 1, self._rng)[0]
        mode = men[speaker].romance.jealousy_mode
        n = next(self._n)
        self._started[n] = now
        plans = [AsidePlan(speaker, self._text(mode, trigger, woman), n=n)]
        if mode in _SOUR:
            sports = [g for g, m in sorted(men.items()) if g not in (speaker, woman.guid)
                      and m.romance.jealousy_mode == "good_sport"]
            if sports and self._rng.random() < DEFUSE_P:
                plans.append(AsidePlan(self._rng.choice(sports), self._text(
                    "defuse", trigger, woman, men[speaker].character_name), counted=False))
        return plans

    def release(self, plan: AsidePlan) -> None:
        """The aside was never said (dropped, silent, cancelled): it gives its place in the
        hour back. Releasing it again, or an uncounted one, does nothing."""
        if plan.counted:
            self._started.pop(plan.n, None)


# -- the women's rivalry ---------------------------------------------------------------------

RIVALRY_P = 0.3  # at jealousy 10
RIVAL_STANCES = frozenset({"drawn", "lust"})
RIVALRY_TEXT = ("{flirter} is flirting with {name} in front of everyone. Cut in and compete for "
                "{their} attention, playful, and never nasty to {flirter}.")


def rivalry_reply(flirter: int, drawn: dict[int, Persona], jealousy: int,
                  rng: random.Random) -> int | None:
    """Another woman who wants the human answers a public flirt with one of her own, with
    p = 0.3 * jealousy / 10. Candidates are the drawn and lust women other than the flirter;
    a competitive one is twice as likely. Use rivalry_text for her turn's extra."""
    rivals = {g: (2.0 if p.romance.style == "competitive" else 1.0) * dials_of(p).mult("jealousy")
              for g, p in sorted(drawn.items())
              if g != flirter and _is_woman(p) and p.romance.stance in RIVAL_STANCES}
    rivals = {g: w for g, w in rivals.items() if w > 0}  # her jealousy dial (tuning) at 0
    if not rivals or rng.random() >= RIVALRY_P * jealousy / 10:
        return None
    return pick_speakers(rivals, 1, rng)[0]


def rivalry_text(flirter: Persona, human: HumanIdentity) -> str:
    return RIVALRY_TEXT.format(flirter=flirter.character_name, name=human.called,
                               their=human.forms[2])


# -- unprompted whispers ---------------------------------------------------------------------

WhisperTrigger = Literal["after_kill", "idle", "late", "evening"]
WHISPER_TRIGGERS = frozenset({"after_kill", "idle", "late", "evening"})
# The planner's own clock (owner, 2026-11-07: "they only respond, never actually initiate"):
# its whispers are why "whisper:start". The event triggers above still draw with WHISPER_P.
START = "start"
WHISPER_P = 0.3
# One member's unprompted whispers (and DM openers) at least this far apart (owner ruling
# 2026-12-05, "a few close ones": about one an hour, from his close circle).
WHISPER_GAP_S = 2400.0
# Lust and drawn women whisper him most; a fond woman at a quarter of a lust woman's weight at
# equal affinity (FOND_SHARE, controller ruling 2026-11-07); men and women with no attitude
# only from warmth (affinity / 50). Only drawn and lust women's whispers are romantic.
WHISPER_WEIGHT = {"lust": 3.0, "drawn": 2.0}
FOND_SHARE = 0.25
ROMANTIC_STANCES = frozenset({"drawn", "lust"})
WHISPER_AFFINITY_SCALE = 50.0
# How far the member dials can move the clock's rate (forward, talkative, the romance lift).
RATE_MULT_MAX = 2.0
# Whatever the rate and the dials: at most this many unprompted whispers in any hour, and two
# of them never closer than this (an event's draw right after the clock's, his AFK return).
WHISPERS_HOUR_MAX = 2
WHISPERS_APART_S = 120.0
WhisperKind = Literal["romantic", "casual"]


def romance_lift(dial: int) -> float:
    """The owner's romance dial (the world's, mind.toml or its override) on the whisper weight
    of the women who want him (drawn, lust): 1.0 at 5, 0.6 at 1, 1.5 at 10. Nobody else's."""
    return 0.5 + dial / 10


def whisper_weight(p: Persona, r: Relationship | None, *, lift: float = 1.0,
                   neutral: bool = False) -> float:
    """How strongly a member is drawn to whisper him first: a drawn or lust woman's attitude
    (WHISPER_WEIGHT) times her forward dial and `lift`, plus anyone's warmth toward him
    (affinity / WHISPER_AFFINITY_SCALE); a fond woman FOND_SHARE of what a lust woman's would
    be at her affinity (forward, no lift); all times the talkative dial. 0: no reason to
    whisper him. `neutral`: as written, with no dial and no lift (the planner's rate scale)."""
    stance = p.romance.stance if _is_woman(p) else "none"
    fwd = 1.0 if neutral else forward(p)
    warmth = max(0.0, r.affinity if r is not None else 0.0) / WHISPER_AFFINITY_SCALE
    if stance == "fond":
        w = FOND_SHARE * (WHISPER_WEIGHT["lust"] * fwd + warmth)
    else:
        attitude = WHISPER_WEIGHT.get(stance, 0.0)
        w = attitude * (1.0 if neutral else fwd * lift) + warmth
    return w if neutral else w * dials_of(p).mult("talkative")


def whisper_kind(p: Persona) -> WhisperKind:
    """What a member's whisper to him starts: romantic from a drawn or lust woman, casual from
    everyone else, a fond woman included (controller ruling 2026-11-07); men are friends."""
    if _is_woman(p) and p.romance.stance in ROMANTIC_STANCES:
        return "romantic"
    return "casual"


class WhisperPlanner:
    """Who whispers the human unprompted, and when. Two ways in:
    - its own clock (due, start): about `per_hour` whispers an hour of his play (mind.toml's
      [talk] whispers_per_hour, which TalkEngine scales with chattiness), each gap GAP_SPREAD
      of the mean, scaled by the member dials of those who could whisper (forward, talkative
      and the romance lift, against the same members as written; at most RATE_MULT_MAX).
      Every due slot draws a whisperer by whisper_weight;
    - an event (maybe: a kill, an idle stretch, the late hour, the evening), which draws with
      p WHISPER_P and, when it lands, takes the clock's slot (the next one is a whole gap
      later), so events never add a second rate on top. With `events` off (TalkEngine: at a
      rate of 0, chattiness 0 included) no event draws either.
    Either way at most WHISPERS_HOUR_MAX in any hour and never two within WHISPERS_APART_S.
    One member's unprompted whispers are at least WHISPER_GAP_S apart, across sessions too,
    so a relog never resets it. There is no per-session cap and no stage or affinity
    threshold; someone with neither an attitude nor warmth has no reason to whisper him.
    Only his close circle (talk/circle.py, [talk] close_circle; owner ruling 2026-12-05) opens:
    every draw (_pool: start, maybe, the DM openers' photo-holder check) and take() read the
    installed circle; with none installed, anyone may.
    Replies to his own whispers never come through here and are never paced
    (select.plan_replies). Call maybe() once per event, not on every tick; due() every tick."""

    def __init__(self, rng: random.Random, *, per_hour: float = 0.0, events: bool = True):
        self._rng = rng
        self._last: dict[int, float] = {}
        self._per_hour = max(0.0, per_hour)
        self.events = events
        self._mult = 1.0  # the member dials' pull on the rate, from the last draw
        self._next_at: float | None = None
        self._seen = 0.0  # the last due() time, for a rescale
        self._said: deque[float] = deque()  # every unprompted whisper in the last hour

    @property
    def next_at(self) -> float | None:
        """When the clock's next whisper is due (None: not drawn yet, or off)."""
        return self._next_at

    def start_session(self) -> None:
        """A new session keeps the pacing (a relog is not a reason to whisper again); its
        clock starts over at the first due()."""
        self._next_at = None

    def set_rate(self, per_hour: float) -> None:
        """A new rate (a reloaded mind.toml or world dial): the pending gap is rescaled, as
        BurstBudget.set_chattiness does; 0 stops the clock."""
        old, self._per_hour = self._per_hour, max(0.0, per_hour)
        if self._per_hour <= 0:
            self._next_at = None
        elif self._next_at is not None and old > 0 and old != self._per_hour:
            left = max(0.0, self._next_at - self._seen)
            self._next_at = self._seen + left * old / self._per_hour

    def _gap(self) -> float | None:
        """A gap of the clock, its rate capped at WHISPERS_HOUR_MAX; a pull of 0 (nobody would
        whisper) keeps the written rate, whose draws then find nobody, so a later dial change
        is still read."""
        rate = min(float(WHISPERS_HOUR_MAX), self._per_hour * (self._mult or 1.0))
        return 3600.0 / rate * self._rng.uniform(*GAP_SPREAD) if rate > 0 else None

    def _reschedule(self, now: float) -> None:
        gap = self._gap()
        self._next_at = None if gap is None else now + gap

    def due(self, now: float, *, hold: bool = False) -> bool:
        """Whether the clock's next whisper is due now. The first call (each session) draws
        the first gap; while `hold` (his raid's or group's fight, its wipe or debrief, his
        AFK, his own talk just now) a due whisper waits, until HOLD_PUSH_S after it ends at
        the soonest."""
        self._seen = now
        if self._per_hour <= 0:
            self._next_at = None
            return False
        if self._next_at is None:
            self._reschedule(now)
            return False
        if hold:
            self._next_at = max(self._next_at, now + HOLD_PUSH_S)
            return False
        return now >= self._next_at

    def refusal(self, now: float) -> str | None:
        """Why one more unprompted whisper does not fit now: "ceiling" (WHISPERS_HOUR_MAX in
        the last hour) or "spacing" (within WHISPERS_APART_S of the last one); None when it
        fits."""
        while self._said and now - self._said[0] >= HOUR_S:
            self._said.popleft()
        if len(self._said) >= WHISPERS_HOUR_MAX:
            return "ceiling"
        if self._said and now - self._said[-1] < WHISPERS_APART_S:
            return "spacing"
        return None

    def _room(self, now: float) -> bool:
        """Whether one more unprompted whisper fits (refusal)."""
        return self.refusal(now) is None

    def inside(self, now: float, guid: int) -> bool:
        """Whether `guid` may open private talk with him now: in his close circle, or anyone
        while no circle is installed (talk/circle.py)."""
        ring = circle.current(now)
        return ring is None or guid in ring

    def _circle(self, now: float, candidates: dict[int, tuple[Persona, Relationship]]):
        """The candidates in his close circle (all of them while none is installed)."""
        ring = circle.current(now)
        return candidates if ring is None else {g: v for g, v in candidates.items() if g in ring}

    def _pool(self, now: float, candidates: dict[int, tuple[Persona, Relationship]],
              lift: float, starts=None) -> dict[int, float]:
        pool = {}
        for g, (p, r) in sorted(self._circle(now, candidates).items()):
            if now - self._last.get(g, -math.inf) < WHISPER_GAP_S:
                continue
            w = whisper_weight(p, r, lift=lift if starts is None else lift * starts(p))
            if w > 0:
                pool[g] = w
        return pool

    def _drawn(self, now: float, pool: dict[int, float]) -> int:
        g = pick_speakers(pool, 1, self._rng)[0]
        self._last[g] = now
        self._said.append(now)
        return g

    def start(self, now: float, candidates: dict[int, tuple[Persona, Relationship]], *,
              lift: float = 1.0, starts=None) -> int | None:
        """The due whisper's whisperer (no WHISPER_P roll), drawn by whisper_weight over
        `candidates` (who could whisper now, with their relationship to him); `lift` is
        romance_lift of the world's dial. The member dials' pull on the rate is read from the
        same candidates and the next gap drawn. None when nobody may whisper now, or the hour
        or the last whisper leaves no room: the slot passes. `starts` ([heat] on): each
        member's own multiplier on that lift (heat's "she starts it"), a function of her
        persona; None: the lift as it is. Only his close circle among them may whisper, so the
        pull is read from those."""
        candidates = self._circle(now, candidates)
        live = sum(whisper_weight(p, r, lift=lift if starts is None else lift * starts(p))
                   for p, r in candidates.values())
        written = sum(whisper_weight(p, r, neutral=True) for p, r in candidates.values())
        if written > 0:
            self._mult = min(RATE_MULT_MAX, live / written)
        self._reschedule(now)
        pool = self._pool(now, candidates, lift, starts)
        if not pool or not self._room(now):
            return None
        return self._drawn(now, pool)

    def take(self, now: float, guid: int) -> bool:
        """A whisper one member starts of her own accord (a flirt she would have typed in his
        raid: TalkEngine._raid_flirt): True, and counted as one of the planner's (her
        WHISPER_GAP_S, the hour's WHISPERS_HOUR_MAX, WHISPERS_APART_S), when those leave room;
        it takes no slot of the clock's. False, and nothing counted, otherwise, outside his close
        circle (inside), and always with the planner off (a rate of 0: the owner's setting stops
        every unprompted whisper)."""
        if (self._per_hour <= 0 or now - self._last.get(guid, -math.inf) < WHISPER_GAP_S
                or not self.inside(now, guid) or not self._room(now)):
            return False
        self._last[guid] = now
        self._said.append(now)
        return True

    def maybe(self, now: float, trigger: WhisperTrigger,
              candidates: dict[int, tuple[Persona, Relationship]]) -> int | None:
        """An event's draw. candidates: the members who could whisper now (online, not AFK),
        with their relationship to the human. Fires with p WHISPER_P while `events` is on and
        the hour and the last whisper leave room; returns the whisperer's guid, starts her
        pacing and, with the clock running, takes its slot."""
        if trigger not in WHISPER_TRIGGERS:
            raise ValueError(f"unknown whisper trigger {trigger!r}")
        if not self.events:
            return None
        pool = self._pool(now, candidates, 1.0)
        if not pool or not self._room(now) or self._rng.random() >= WHISPER_P:
            return None
        g = self._drawn(now, pool)
        if self._per_hour > 0:
            self._reschedule(now)
        return g
