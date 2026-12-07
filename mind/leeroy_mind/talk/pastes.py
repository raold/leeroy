"""Machine text in his chat (variety track D1; human-likeness round 1, Task 1): his addons'
pastes (Details!, Recount and Skada meters, RBS, flask and food checks), boss-mod announces and
GM dot-commands. A burst of pastes is answered once; announces and commands never."""
import random
import re
from dataclasses import dataclass
from typing import Literal, Sequence

from leeroy_mind.storage.rows import ChatLineRow

# The fixed openings of an addon paste, named by its kind. "Details!:" also catches a Details!
# head that DETAILS_HEAD_RE cannot read (an hour-long segment, no time bracket).
ADDON_RE = re.compile(r"^\s*(?:(?P<meter>Recount - |Skada: |Details!:)|(?P<check>RBS::|<Flask|<Food|\[RBS\]))",
                      re.I)
# A Details! report's head; its time is effective (EF) or activity (AC) time.
DETAILS_HEAD_RE = re.compile(r"^\s*Details!:\s*(?P<metric>.+?)\s+for\s+(?P<segment>.+?)\s*"
                             r"\[(?P<m>\d+):(?P<s>\d\d)(?:\s*(?:EF|AC))?\]", re.I)
# A meter row, Details! dot leaders included: "1. Name ...... 5.13M (327.4k, 91.8%)".
NUMBERED_RE = re.compile(r"^\s*(?P<rank>\d+)\.\s+(?P<name>\S+)\s+(?:\.{2,}\s*)?[\d.,]+[kKmMbB]?\s*\(", re.I)
# A buff check row: "<Flask or two Elixirs>: Belra, Dunna". A status tag of his own is not one.
CHECK_TAG_RE = re.compile(r"^\s*<(?P<tag>[^<>]{2,40})>\s*:\s*(?P<names>\S.*)", re.I)
OWNER_TAGS = ("AFK", "DND", "Away", "Busy")
_OWNER_TAGS = frozenset(t.casefold() for t in OWNER_TAGS)
# A boss-mod announce, by its shape only: it opens on a raid-target marker or the mod's own tag
# ("DBM:", "[DBM]", "<BigWigs>"), on a pull or respawn timer, or is a timer bar posted to chat
# ("Freya trash respawn 114:22": capitalised, nothing after the time). A typed line of his taken
# for one is never answered, so a word of his ("bw is broken", "dbm says pull in 5", "he respawns
# in 2:00 btw") never counts, and the generic "X on Name" form is left out.
_MARK = r"\{(?:rt[1-8]|star|circle|diamond|triangle|moon|square|cross|x|skull)\}"
_MOD_TAG = r"[<\[]?(?:DBM|Deadly Boss Mods|BigWigs|Big Wigs|BW)[:\]>]"
DBM_RE = re.compile(rf"^\s*(?:{_MARK}|{_MOD_TAG})|^\s*combat starts(?: in)? \d+|^\s*respawns? in \d+:\d\d\b"
                    r"|(?-i:^\s*[A-Z][\w'-]*(?: [\w'-]+){0,3} respawn \d+:\d\d\s*$)", re.I)
# A GM command: one dot, then the command ("..ok", "..go on" are his).
GM_RE = re.compile(
    r"^\s*\.(?:gm|go|tele|instance|lookup|additem|learn|modify|npc|reload|server|aura|unaura|revive|die"
    r"|summon|appear|playerbots|account|ban|kick|mute|reset|list|debug|cheat|morph|demorph|levelup"
    r"|achievement|quest|character|pet|gobject|event|wp|honor|arena|bf|mmap|titles|transmog|leeroy|bot)\b",
    re.I)

MachineKind = Literal["meter", "check", "dbm", "gm"]

PASTE_BURST_S = 60.0
PASTE_SETTLE_S = 5.0


def machine_kind(text: str) -> MachineKind | None:
    """What machine wrote this line of his: "meter" or "check" (an addon paste), "dbm" (a
    boss-mod announce) or "gm" (a GM command); None for his own words."""
    if DETAILS_HEAD_RE.match(text) or NUMBERED_RE.match(text):
        return "meter"
    if m := ADDON_RE.match(text):
        return m.lastgroup
    if DBM_RE.match(text):
        return "dbm"
    if (m := CHECK_TAG_RE.match(text)) and m["tag"].strip().casefold() not in _OWNER_TAGS:
        return "check"
    if GM_RE.match(text):
        return "gm"
    return None


def is_addon_row(text: str) -> bool:
    """Machine text of any kind (machine_kind): never his speech."""
    return machine_kind(text) is not None


# His addons' automatic whispers (2026-11-15: on 11-09, 40 boss-mod auto-replies such as "<DBM>
# <name> has wiped on ..." were stored as his whispers and 34 were answered): a whisper that opens
# on a known addon's own <Tag> or [Tag] (ADDON_TAGS, any case), or on an auto-reply marker. A tag
# he types himself ("<AFK> back in 5", "<Sigh> fine"), "<3" and his pasted <Flask> checks are his.
ADDON_TAGS = ("DBM", "Deadly Boss Mods", "BigWigs", "Big Wigs", "BW", "DXE", "GTFO",
              "RCLootCouncil", "RCLC", "Details!", "Details", "Recount", "Skada", "Omen", "WIM",
              "AtlasLoot", "Questie", "QuestHelper", "HealBot", "VuhDo", "Decursive",
              "Auctioneer", "Gatherer", "Postal", "Prat", "AutoReply", "Auto Reply", "Auto-Reply")
_ADDON_TAG = re.compile(r"^\s*[<\[](?:" + "|".join(re.escape(t) for t in ADDON_TAGS)
                        + r")[>\]]", re.I)
_AUTO_REPLY = re.compile(r"^\s*auto[- ]?(?:reply|response)\s*:", re.I)


def is_addon_whisper(text: str) -> bool:
    """A whisper his addon sent by itself, not his words: never stored as his line, never
    answered (app._on_chat)."""
    return bool(_ADDON_TAG.match(text) or _AUTO_REPLY.match(text))


def paste_kind(text: str) -> str:
    """"check" for a buff, flask or food check, else "meter" (damage and healing meters)."""
    return "check" if machine_kind(text) == "check" else "meter"


@dataclass
class PasteBurst:
    channel: str
    to_guid: int
    started: float
    rows: list[ChatLineRow]


_RBS_RE = re.compile(r"^\s*RBS::[^:]*:\s*(?P<names>.+)$", re.I)
_FLASK_RE = re.compile(r"^\s*<(?:Flask|Food)[^>]*>\s*(?P<names>.+)$", re.I)


def _clean(token: str) -> str:
    """A captured name without trailing punctuation, a "(BoS)" note or a "-Realm" suffix."""
    return token.split("(")[0].strip(":,.;").split("-")[0].strip(":,.;").casefold()


def row_members(row: ChatLineRow, by_name: dict[str, int]) -> list[int]:
    """The members one row names: the name of a numbered row, or the names after an RBS,
    Flask or Food row's marker or any check row's <Tag>: ("<Power Word: Fortitude>: A, B")."""
    m = NUMBERED_RE.match(row.text)
    if m:
        tokens = [m["name"]]
    else:
        m = _RBS_RE.match(row.text) or _FLASK_RE.match(row.text) or CHECK_TAG_RE.match(row.text)
        tokens = re.split(r"[\s,]+", m["names"]) if m else []
    out: list[int] = []
    for t in tokens:
        guid = by_name.get(_clean(t))
        if guid is not None and guid not in out:
            out.append(guid)
    return out


def _by_name(names: dict[int, str]) -> dict[str, int]:
    return {n.casefold(): g for g, n in names.items()}


def named(rows: Sequence[ChatLineRow], names: dict[int, str]) -> list[int]:
    """Members named on a row, in row order, each once."""
    by_name = _by_name(names)
    out: list[int] = []
    for r in rows:
        for guid in row_members(r, by_name):
            if guid not in out:
                out.append(guid)
    return out


def row_naming(rows: Sequence[ChatLineRow], guid: int, names: dict[int, str]) -> ChatLineRow | None:
    """The first row that names `guid`."""
    by_name = _by_name(names)
    return next((r for r in rows if guid in row_members(r, by_name)), None)


def focus_row(rows: Sequence[ChatLineRow], rng: random.Random) -> ChatLineRow:
    """The first or last numbered row, else the first row."""
    numbered = [r for r in rows if NUMBERED_RE.match(r.text)]
    if not numbered:
        return rows[0]
    return rng.choice([numbered[0], numbered[-1]])
