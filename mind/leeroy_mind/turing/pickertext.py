"""The picker's text rules: how a line is masked and its typography evened out before the picker
reads it, the channel tags and the context lines. picker/ follows the same normalize, channel_tag and
context_hash; tests/fixtures/picker_text_golden.json holds the cases both must pass. Read only on
mind.db, and nothing here prints a line's text."""
import hashlib
import json
import re
from pathlib import Path
from typing import Sequence

from . import blind, corpus
from .cli import _his_names

MASKS = ("[NAME]", "[PLACE]", "[GUILD]")
CHANNEL_TAGS = ("whisper", "dm", "guild", "party", "raid", "discord")
CONTEXT_LINES = 4
_MASK = re.compile("(" + "|".join(map(re.escape, MASKS)) + ")")
_APOSTROPHES = str.maketrans("", "", "'’‘ʼ")


def normalize(text: str) -> str:
    """Lower case but for the mask tokens, no apostrophes, no closing . ! ? or ellipsis, single
    spaces."""
    parts = _MASK.split(text.translate(_APOSTROPHES))
    low = "".join(p if p in MASKS else p.lower() for p in parts)
    return " ".join(low.split()).rstrip(".!?… ")


def channel_tag(channel: str) -> str:
    """The tag of a stored channel; a Discord channel is stored as its bare layout id."""
    if channel == "whisper":
        return "whisper"
    if channel.startswith(("dm:", "gdm:")):
        return "dm"
    if channel in ("party", "raid"):
        return channel
    if channel == "raid_warning":
        return "raid"
    if channel in ("guild", "officer", "say", "yell"):
        return "guild"
    return "discord"


def context_hash(lines: Sequence[str]) -> str:
    """What picker/ stores beside a reply for the lines it answers (its public.asked)."""
    return hashlib.blake2b(json.dumps(list(lines)).encode(), digest_size=8).hexdigest()


def context_lines(conn, ref: str, *, human: int, n: int = CONTEXT_LINES) -> list[corpus.Line]:
    """Up to `n` lines before `ref` in its corpus conversation, oldest first; none for a ref the
    corpus does not hold."""
    found = corpus.read_refs(conn, [ref], human=human)
    if not found or n <= 0:
        return []
    line = found[0]
    query, make, spoken = ((corpus._CHAT, corpus._chat, corpus._spoken_chat)
                           if ref.startswith("c:") else
                           (corpus._DISCORD, corpus._discord, corpus._spoken_discord))
    rows = conn.execute(query + "channel = ? AND (ts, id) < (?, ?)" + spoken(corpus.tables(conn))
                        + " ORDER BY ts DESC, id DESC", (line.channel, line.ts, int(ref[2:])))
    out: list[corpus.Line] = []
    for row in rows:
        before = make(row, human)
        if before is not None and before.conv == line.conv:
            out.append(before)
            if len(out) == n:
                break
    return out[::-1]


def context_for(conn, ref: str, *, human: int, n: int = CONTEXT_LINES) -> list[str]:
    """The text of `context_lines`, as typed."""
    return [x.text for x in context_lines(conn, ref, human=human, n=n)]


class Masker:
    """Masks a line the way the blind judges see it (blind.mask, the same names and places)."""

    def __init__(self, conn, *, human: int, data_dir: Path):
        self.human, self.data_dir = human, Path(data_dir)
        self.refresh(conn)

    def refresh(self, conn) -> None:
        cfg = blind.load_local(self.data_dir)
        self.names = blind._all_names(conn, self.human, _his_names(conn, self.data_dir))
        self.places = blind._places(conn, cfg)
        self.guilds = cfg.guild_names

    def __call__(self, text: str) -> str:
        return blind.mask(text, self.names, self.places, self.guilds)


def prepared(texts: Sequence[str], masker: Masker) -> list[str]:
    return [normalize(masker(t)) for t in texts]
