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


# -- one structured paste (human-likeness round 1, Task 9) ---------------------------------------

PASTE_SECOND_P = 0.35
PASTE_JOKE_SHARE = 95.0  # his share at or above it: the second answer always comes

_HEAD_RE = re.compile(r"^\s*(?P<addon>Details!|Recount|Skada)\s*[-:]\s*(?P<metric>.+?)"
                      r"(?:\s+for\s+(?P<segment>.+?))?\s*(?:\[(?:(?P<h>\d+):)?(?P<m>\d+):(?P<s>\d\d)(?:\s*(?:EF|AC))?\])?\s*$", re.I)
_ROW_RE = re.compile(r"^\s*(?P<rank>\d+)\.\s+(?P<name>\S+)\s+(?:\.{2,}\s*)?(?P<amount>[\d.,]+[kKmMbB]?)\s*"
                     r"\(\s*(?:(?P<per>[\d.,]+[kKmMbB]?)\s*(?:,\s*(?P<share>\d+(?:\.\d+)?)\s*%)?|(?P<only>\d+(?:\.\d+)?)\s*%)\s*\)")
_CHECK_RBS_RE = re.compile(r"^\s*RBS::\s*(?P<tag>[^:]*?)\s*:\s*(?P<names>\S.*)$", re.I)
_CHECK_FLASK_RE = re.compile(r"^\s*<(?P<tag>(?:Flask|Food)[^>]*)>\s*(?P<names>\S.*)$", re.I)


@dataclass(frozen=True)
class MeterRow:
    rank: int
    name: str
    amount: str
    per_s: str
    share: float | None


@dataclass(frozen=True)
class Paste:
    kind: str  # "meter" or "check"
    addon: str
    metric: str
    segment: str
    duration_s: int | None
    rows: tuple[MeterRow, ...]
    checks: tuple[tuple[str, tuple[str, ...]], ...]


def _display(token: str) -> str:
    """A name as written, without a "(BoS)" note, a "-Realm" suffix or trailing punctuation."""
    return token.split("(")[0].strip(":,.;").split("-")[0].strip(":,.;")


def _check_row(text: str) -> tuple[str, list[str]] | None:
    m = _CHECK_RBS_RE.match(text) or _CHECK_FLASK_RE.match(text) or CHECK_TAG_RE.match(text)
    if not m:
        return None
    names = [n for n in (_display(t) for t in re.split(r"[\s,]+", m["names"])) if re.search(r"[^\W\d_]", n)]
    return (m["tag"].strip() or "Missing", names) if names else None


def parse_burst(rows: Sequence[ChatLineRow]) -> Paste:
    """One paste from a burst of his addon rows: a meter's head and numbered rows, or a buff
    check's <Tag>: names rows."""
    addon = metric = segment = ""
    duration: int | None = None
    meter: list[MeterRow] = []
    checks: dict[str, list[str]] = {}
    for r in rows:
        if m := _HEAD_RE.match(r.text):
            if not addon:
                addon = m["addon"].rstrip("!").capitalize()
                metric = re.sub(r"\s+done$", "", m["metric"].strip().rstrip(":").strip().casefold())
                segment = re.sub(r"\s*\[[^\]]*\]$", "", m["segment"] or "").rstrip(":")
                segment = re.sub(r"[,\s]*\d+:\d\d(?::\d\d)?\s*-\s*\d+:\d\d(?::\d\d)?$", "", segment).strip()
                duration = int(m["h"] or 0) * 3600 + int(m["m"]) * 60 + int(m["s"]) if m["m"] else None
        elif m := _ROW_RE.match(r.text):
            share = m["share"] or m["only"]
            meter.append(MeterRow(int(m["rank"]), _display(m["name"]).rstrip("."), m["amount"],
                                  m["per"] or "", float(share) if share else None))
        elif (c := _check_row(r.text)) is not None:
            known = checks.setdefault(c[0], [])
            known.extend(n for n in c[1] if n.casefold() not in {k.casefold() for k in known})
    kind = "check" if rows and all(paste_kind(r.text) == "check" for r in rows) else "meter"
    return Paste(kind, addon, metric, segment, duration, tuple(meter),
                 tuple((t, tuple(n)) for t, n in checks.items()))


def is_head(text: str) -> bool:
    """A meter's head row ("Details!: Damage Done for X [0:16 EF]"): it opens a paste."""
    return bool(_HEAD_RE.match(text))


def _clock(seconds: int) -> str:
    h, rest = divmod(seconds, 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60}:{rest % 60:02d}"


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _mine(paste: Paste, name: str) -> MeterRow | None:
    return next((r for r in paste.rows if name and r.name.casefold() == name.casefold()), None)


def his_share(paste: Paste, *, human: int, names: dict[int, str]) -> float | None:
    """His own share of a meter, by his character's name; None when he is not on it."""
    row = _mine(paste, names.get(human, ""))
    return row.share if row else None


def meaning(paste: Paste, *, guid: int, names: dict[int, str], human: int, called: str) -> str:
    """What the paste means to this member: her own rank and share, or that she is not on it."""
    if paste.kind == "check":
        mine = [t for t, who in paste.checks if names.get(guid, "").casefold() in {w.casefold() for w in who}]
        if not mine:
            return f"{called} pasted a buff check: you aren't on it."
        return f"{called} pasted a buff check: you're listed under {', '.join(f'<{t}>' for t in mine)}."
    what = " ".join(p for p in (paste.addon, paste.metric) if p) or "his meter"
    head = f"{called} pasted {what}" + (f" for {paste.segment}" if paste.segment else "")
    if paste.duration_s is not None:
        head += f" ({_clock(paste.duration_s)})"
    parts = []
    his = _mine(paste, names.get(human, ""))
    if his is not None and his.share is not None:
        parts.append(f"he did {his.share:.1f}%")
    her = _mine(paste, names.get(guid, ""))
    if her is None:
        parts.append("you aren't on it")
    else:
        share = f" at {her.share:.1f}%" if her.share is not None else ""
        parts.append(f"you were {_ordinal(her.rank)}{share}")
    return f"{head}: {'; '.join(parts)}."


def what_pasted(paste: Paste) -> str:
    return "a buff check" if paste.kind == "check" else f"his {paste.metric} meter" if paste.metric else "his meter"


def summary(paste: Paste, *, called: str) -> str:
    """The paste as the one line of chat every member sees in place of its rows."""
    if paste.kind == "check":
        n = len(paste.checks)
        return f"({called} pasted a buff check: {n} check{'' if n == 1 else 's'})"
    n = len(paste.rows)
    bits = [b for b in (paste.addon, paste.segment,
                        _clock(paste.duration_s) if paste.duration_s is not None else "",
                        f"{n} row{'' if n == 1 else 's'}") if b]
    return f"({called} pasted {what_pasted(paste)}: {', '.join(bits)})"


# The game channels a paste of his is read from: never a whisper, a Discord line (a DM, a group DM
# or a channel) or officer chat, since the episode block gives it to everyone in his group.
PASTE_CHANNELS = ("party", "raid", "raid_warning", "guild", "say", "yell")


def recent_paste(conn, *, human: int, now: float, window_s: float = 180.0) -> tuple[Paste, float] | None:
    """His newest paste burst (the rows of one kind, each within PASTE_BURST_S of the next) that
    ended within `window_s` before `now`, with the time of its last row. Only PASTE_CHANNELS are
    read."""
    found = conn.execute(
        "SELECT id, ts, channel, from_guid, from_name, to_guid, text, map, zone, session_id, thread_id, origin "
        f"FROM chat_line WHERE from_guid=? AND origin='human' AND channel IN ({','.join('?' * len(PASTE_CHANNELS))}) "
        "AND ts BETWEEN ? AND ? ORDER BY ts DESC, id DESC LIMIT 400",
        (human, *PASTE_CHANNELS, now - window_s, now)).fetchall()
    burst: list[ChatLineRow] = []
    kind = ""
    for t in found:
        row = ChatLineRow(*t)
        k = machine_kind(row.text)
        if k not in ("meter", "check"):
            if burst:
                break
            continue
        if burst and (k != kind or row.channel != burst[-1].channel
                      or burst[-1].ts - row.ts > PASTE_BURST_S):
            break
        kind = k
        burst.append(row)
        if is_head(row.text):  # the head opens its paste: an older row is another's
            break
    if not burst:
        return None
    burst.reverse()
    return parse_burst(burst), burst[-1].ts
