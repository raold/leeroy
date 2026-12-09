"""What a speaking turn is. A turn is at most 2 typed lines (3 for a bit); the loop guards
count turns, not lines."""
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from leeroy_mind.llm.scheduler import Priority

if TYPE_CHECKING:  # talk.shape imports this module
    from leeroy_mind.talk.shape import ShapeDraw


class TurnKind(StrEnum):
    REPLY_HUMAN = "reply_human"
    CONTINUE = "continue"
    OPEN = "open"
    GREET = "greet"
    GZ = "gz"
    KILL = "kill"
    WIPE_REACT = "wipe_react"
    CALLOUT = "callout"
    URGENT = "urgent"
    BIT = "bit"
    ASIDE = "aside"
    FLIRT = "flirt"
    WHISPER = "whisper"
    GOODNIGHT = "goodnight"
    EMOTE_REACT = "emote_react"  # a member's line after his text emote (talk/emotes.py)


@dataclass(slots=True)
class Turn:
    kind: TurnKind
    speaker: int
    channel: str
    to_guid: int = 0
    addressee: int | None = None
    instruction: str = ""
    deadline: float = 0.0
    priority: Priority = Priority.SOCIAL
    trigger_line: int | None = None
    bit: object | None = None
    max_lines: int = 2
    delay: float = 0.0
    template: str | None = None
    discord_draw: float | None = None  # a channel message's length band, drawn once (discord_length.band)
    # its reply shape ([talk] shape, talk/shape.py ShapeDraw), drawn as she starts composing
    # (Pipeline._draw_shape); None: today's length
    shape: "ShapeDraw | None" = None
    # what just happened, as her prompt's block showed it ([talk] episodes, talk/episodes.py),
    # set as the prompt is composed: what restraint lets her lines claim (talk/restraint.py)
    facts: tuple[str, ...] = ()
    # her prompt says she is only now seeing his message: the late note of her DM answer
    # (discord.talk instruction_noted, owntime.late_note), set each time it is composed, or a
    # carried DM's CARRY_TEXT (life.service carry_turn). Restraint keeps her saying so
    # (RestraintCtx.late), as it does under a LATE shape
    late_note: bool = False
