"""What he saw around a captured reply prompt (`bakeoff_turn`), category by category, read from the
stored events and his own lines in the window before it, and only what the speaker saw too: her
match, her fight, his paste naming her, his death while she was in his group or his zone. Each
category gives at most one Observed per prompt, the newest."""
import json
import re
import sqlite3
from dataclasses import dataclass

from leeroy_mind.talk.pastes import NUMBERED_RE, machine_kind
from leeroy_mind.text import estimate_tokens
from leeroy_mind.wow import BATTLEGROUNDS, BOSS_NAMES, DUNGEON_BOSS_NAMES, boss_name

CATEGORIES = ("bg_result", "boss_name_block", "kill_time", "meter_rank", "his_death", "achievement")
# The talk channels of a game prompt; Discord, DM, group-DM and voice turns are not one.
GAME_CHANNELS = ("guild", "officer", "party", "raid", "raid_warning", "say", "yell", "whisper")
REPLY = "reply_human"
METER_S = 180.0        # his meter paste before the prompt
DEATH_S = 180.0        # his death before the prompt
ACHIEVEMENT_S = 120.0  # an achievement before the prompt, with a guild gz after it
ENGAGE_S = 3600.0      # an engage further back than this before the kill is another fight's
ZONE_S = 7 * 86400.0   # how far back a member's zone is looked up (as the awareness card does)
_GZ = re.compile(r"\b(?:gz+|grats|gratz|grtz|congrats|congratulations)\b", re.I)


@dataclass(frozen=True)
class PromptTurn:
    id: int
    ts: float
    guid: int
    channel: str
    kind: str
    prompt: str
    tokens: int = 0  # the request's estimated tokens: the system message and the prompt


@dataclass(frozen=True)
class Observed:
    category: str
    values: tuple[str, ...]
    at: float  # the event's time, mind seconds


def _json(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _ids(values) -> set[int]:
    return {v for v in values if type(v) is int} if isinstance(values, (list, tuple)) else set()


def prompt_turns(conn: sqlite3.Connection, *, start: float, end: float,
                 kinds: tuple[str, ...] | None = (REPLY,)) -> list[PromptTurn]:
    """The captured game prompts in [start, end], oldest first: his replies by default, every kind
    with kinds=None. The prompt is the first user message (the composed one; a retry adds its hint
    after it)."""
    sql = ("SELECT id, ts, guid, channel, kind, messages FROM bakeoff_turn "
           f"WHERE ts BETWEEN ? AND ? AND channel IN ({','.join('?' * len(GAME_CHANNELS))})")
    args = [start, end, *GAME_CHANNELS]
    if kinds is not None:
        sql += f" AND kind IN ({','.join('?' * len(kinds))})"
        args += kinds
    out = []
    for id_, ts, guid, channel, kind, messages in conn.execute(sql + " ORDER BY ts, id", args):
        msgs = _json(messages)
        msgs = [m for m in msgs if isinstance(m, dict) and isinstance(m.get("content"), str)] \
            if isinstance(msgs, list) else []
        user = next((m["content"] for m in msgs if m.get("role") == "user"), None)
        if user is None:
            continue
        system = next((m["content"] for m in msgs if m.get("role") == "system"), "")
        out.append(PromptTurn(id_, ts, guid, channel, kind, user,
                              estimate_tokens(system) + estimate_tokens(user)))
    return out


def _events(conn, kinds: tuple[str, ...], start: float, end: float, *, guid: int | None = None):
    """(ts, payload) of these event types in [start, end] (of `guid`'s, when given), newest
    first."""
    sql = (f"SELECT ts, payload FROM game_event WHERE type IN ({','.join('?' * len(kinds))}) "
           "AND ts BETWEEN ? AND ?")
    args = [*kinds, start, end]
    if guid is not None:
        sql += " AND guid=?"
        args.append(guid)
    for ts, payload in conn.execute(sql + " ORDER BY ts DESC, id DESC", args).fetchall():
        if isinstance(p := _json(payload), dict):
            yield ts, p


def _name(conn, guid: int) -> str:
    row = conn.execute("SELECT name FROM cast_member WHERE guid=?", (guid,)).fetchone()
    return row[0] if row and isinstance(row[0], str) else ""


def his_names(conn, human: int) -> tuple[str, ...]:
    """The name he chats under (meta human_name, kept for meta human_guid), else the roster's."""
    meta = dict(conn.execute(
        "SELECT key, value FROM meta WHERE key IN ('human_guid', 'human_name')"))
    name = meta.get("human_name") if meta.get("human_guid") == str(human) else None
    name = name or _name(conn, human)
    return (name,) if name else ()


def _bg(conn, turn: PromptTurn, start: float) -> Observed | None:
    """Her match: the newest bg_end (or a later bg_score, which lists its players by row) with
    her in it, of a battleground with a name (not an arena)."""
    for ts, p in _events(conn, ("bg_end", "bg_score"), start, turn.ts):
        rows = p.get("rows") if isinstance(p.get("rows"), list) else []
        players = _ids(p.get("members")) | _ids([r.get("guid") for r in rows
                                                 if isinstance(r, dict)])
        name = BATTLEGROUNDS.get(p["bg_type"]) if type(p.get("bg_type")) is int else None
        if name and turn.guid in players:
            return Observed("bg_result", (name,), ts)
    return None


def _fight(conn, turn: PromptTurn, start: float) -> list[Observed]:
    """Her fight: the newest boss killed or wiped with her listed; its name, and its length by the
    server's clock from its engage."""
    for ts, p in _events(conn, ("boss",), start, turn.ts):
        if p.get("state") not in ("killed", "wiped") or turn.guid not in _ids(p.get("members")):
            continue
        out = []
        key = (p.get("map"), p.get("boss_id"))
        given = p.get("boss_name") if isinstance(p.get("boss_name"), str) else ""
        name = None
        if all(type(k) is int for k in key):
            # wow.boss_name's order (the bridge's name, then the raids' table), then the dungeons'
            name = (boss_name(*key, given) if given.strip() or key in BOSS_NAMES
                    else DUNGEON_BOSS_NAMES.get(key))
        if name:
            out.append(Observed("boss_name_block", (name,), ts))
        engaged = next((e for _, e in _events(conn, ("boss",), ts - ENGAGE_S, ts)
                        if e.get("state") == "engaged"
                        and (e.get("instance_id"), e.get("boss_id")) == (p.get("instance_id"),
                                                                         p.get("boss_id"))), None)
        if engaged and type(engaged.get("ts")) is int and type(p.get("ts")) is int \
                and p["ts"] > engaged["ts"]:
            out.append(Observed("kill_time", (f"{(p['ts'] - engaged['ts']) / 1000:.1f}",), ts))
        return out
    return []


def _meter(conn, turn: PromptTurn, human: int) -> Observed | None:
    """Her rank on his newest meter paste row (party or raid) that names her."""
    name = _name(conn, turn.guid).casefold()
    if not name:
        return None
    for ts, text in conn.execute(
            "SELECT ts, text FROM chat_line WHERE from_guid=? AND origin='human' AND channel IN "
            "('party', 'raid') AND ts BETWEEN ? AND ? ORDER BY ts DESC, id DESC",
            (human, turn.ts - METER_S, turn.ts)).fetchall():
        m = NUMBERED_RE.match(text) if machine_kind(text) == "meter" else None
        if m and m["name"].rstrip(".").casefold() == name:
            return Observed("meter_rank", (str(int(m["rank"])),), ts)
    return None


def _zone(conn, guid: int, at: float):
    row = conn.execute("SELECT payload FROM game_event WHERE type='zone' AND guid=? "
                       "AND ts BETWEEN ? AND ? ORDER BY ts DESC, id DESC LIMIT 1",
                       (guid, at - ZONE_S, at)).fetchone()
    payload = _json(row[0]) if row else None
    return payload.get("zone_id") if isinstance(payload, dict) else None


def _vantage(conn, human: int, guid: int, at: float) -> bool:
    """Whether she could see him at `at`: in his last group, or in his zone."""
    row = conn.execute("SELECT payload FROM game_event WHERE type='group' AND ts<=? "
                       "ORDER BY ts DESC, id DESC LIMIT 1", (at,)).fetchone()
    group = _json(row[0]) if row else None
    if isinstance(group, dict) and guid in (_ids(group.get("members"))
                                            | _ids([group.get("leader_guid")])):
        return True
    his = _zone(conn, human, at)
    return his is not None and his == _zone(conn, guid, at)


def _his_death(conn, turn: PromptTurn, human: int, names: tuple[str, ...]) -> Observed | None:
    death = next(_events(conn, ("death",), turn.ts - DEATH_S, turn.ts, guid=human), None)
    if death is None or not names or not _vantage(conn, human, turn.guid, death[0]):
        return None
    return Observed("his_death", names, death[0])


def _achievement(conn, turn: PromptTurn) -> Observed | None:
    """The newest achievement (anyone's) that guild chat congratulated before the prompt's line."""
    for ts, p in _events(conn, ("achievement",), turn.ts - ACHIEVEMENT_S, turn.ts):
        name = p.get("name").strip() if isinstance(p.get("name"), str) else ""
        if name and any(_GZ.search(text) for (text,) in conn.execute(
                "SELECT text FROM chat_line WHERE channel='guild' AND ts>? AND ts<=?",
                (ts, turn.ts))):
            return Observed("achievement", (name,), ts)
    return None


def observed(conn: sqlite3.Connection, turn: PromptTurn, *, human: int, window_s: float = 300.0,
             names: tuple[str, ...] = ()) -> list[Observed]:
    """What he saw that the speaker saw too, before the prompt: her match and her fight within
    `window_s`, his paste and his death within 180 s, an achievement within 120 s. `names` are his
    names as a prompt may call him; none given, the one in mind.db."""
    start = turn.ts - window_s
    names = tuple(n for n in names if n and n.strip()) or his_names(conn, human)
    found = [_bg(conn, turn, start), *_fight(conn, turn, start), _meter(conn, turn, human),
             _his_death(conn, turn, human, names), _achievement(conn, turn)]
    return [o for o in found if o is not None]
