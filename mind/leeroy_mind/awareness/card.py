"""Bounded reads of existing observations, without commits, migrations or model calls."""
from dataclasses import dataclass
import json
import math
import re
import sqlite3
import time
from types import SimpleNamespace

from leeroy_mind.bodies import ALL
from leeroy_mind.guild.raids import shown_kills
from leeroy_mind.claims.store import nearest
from leeroy_mind.claims.visibility import claim_visible
from leeroy_mind.culture.wowcal import BOOT_KEY, load_boot
from leeroy_mind.discord.channels import (OFFICER_GAME, is_private, is_discord, is_restricted,
                                         is_group, is_officer_channel, same_medium)
from leeroy_mind.talk.emote_names import ROMANTIC_EMOTES
from leeroy_mind.memory.recall import scope_ok, whisper_ok
from leeroy_mind.personas.facts import conflicts as persona_conflicts, facts_of_json, owner_texts
from leeroy_mind.realm.action_store import released_members
from leeroy_mind.talk.battleground import match_lines
from leeroy_mind.talk.episodes import EPISODE_WINDOW_S
from leeroy_mind.text import estimate_tokens, strip_wow_markup
from leeroy_mind.wow import MAP_NAMES, NON_FIGHT_STEPS, PVP_DEATH_S, boss_name

RECENT_S = 15 * 60
DAY_S = 86400
SIGNUPS_PER_EVENT = 4
GAME_CALENDAR_LINES = 4  # a game card's Upcoming calendar part (round 1 task 20, P10)
PRIORITY = ("game", "match", "context", "here", "recent", "claims", "raid", "calendar", "standing",
            "decisions", "bank", "drama")
DECISION_LINES, POLL_LINES = 5, 2
HOLD_CODES = frozenset({"raid", "offline_raid", "training", "benchmark", "realm_event", "realm_day"})
_CODE = re.compile(r"[a-zA-Z0-9_-]{1,48}\Z")
# The game's chat channels: a game prompt's Chat shows their lines with the channel of each, and
# its instruction says where she answers, so a game turn's card repeats neither (talk/awareness.py
# passes them no reply and no thread of that chat, and the channel's name alone makes no
# Conversation part).
GAME_CHANNELS = frozenset({"guild", "officer", "party", "raid", "raid_warning", "say", "yell", "whisper"})
# The game_event kinds whose Recent events lines the "What just happened" block says instead
# (CardContext.recent False): her group's boss kills, her deaths, loot and achievements. Her
# battleground is the match part's, never a Recent events line. Emotes at her and his whispers
# are no episode and stay.
EPISODE_KINDS = frozenset({"boss", "death", "loot_won", "achievement"})
RECENT_LINES = 5


@dataclass(frozen=True)
class ContextItem:
    """Caller-supplied text with its original channel and audience.

    Unknown/Discord channel names require explicit reader guids. Whisper items also
    require the original two participants and a matching private reply context.
    """
    text: str
    channel: str = "guild"
    from_guid: int = 0
    to_guid: int = 0
    readers: tuple[int, ...] | None = None


@dataclass(frozen=True)
class CardContext:
    """Inputs owned by the future conversation caller; all content slots default empty.

    channel/purpose describe the current room; readers authorizes a non-WoW room.
    to_guid is the private reply partner. thread is chronological visible context;
    reply_to is the particular message answered; pins are relevant pinned messages;
    discord_events are reactions, mentions or replies directed at this member.
    embedding is an optional already-computed 512d query vector in the claims model's
    space. No embedding is computed here. now pins expiry and recency for replay.
    """
    channel: str = ""
    purpose: str = ""
    to_guid: int = 0
    readers: tuple[int, ...] | None = None
    thread: tuple[ContextItem, ...] = ()
    reply_to: ContextItem | None = None
    pins: tuple[ContextItem, ...] = ()
    discord_events: tuple[ContextItem, ...] = ()
    embedding: bytes | None = None
    now: float | None = None
    names: dict[int,str] | None = None  # live rendering; CLI retains its diagnostic identifiers
    romance_activities: bool = False
    jealousy: float = 0
    server: bool = False
    here: tuple[str, ...] = ()
    self_line: str = ''
    decisions: bool = False  # [decisions] enabled: the Decisions part (D4)
    decision_kinds: frozenset[str] | None = None  # the kinds switched on (None: every kind)
    intents: tuple[str, ...] = ()  # her own plans from his strings (godmode), caller-filtered
    holidays: bool = False  # culture's server calendar ([culture] calendar): its events join Upcoming
    # her attendance counts under "Your standing"; the live caller turns them off outside talk
    # about raids and rosters ([talk] coherence: "5 benched" leaked into answers about anything)
    attendance: bool = True
    # the turn carries talk/grounding.py's raid and guild card ([talk] wow_grounding), which says
    # the raid, its loot, her DKP and the next raid night: this card leaves those out
    grounded: bool = False
    day_plans: bool = False
    # False: Recent events leaves out the EPISODE_KINDS lines, and a game card's Battleground part
    # a match that ended inside the block's window (episodes.EPISODE_WINDOW_S), which the turn's
    # "What just happened" block ([talk] episodes) says; a match being played stays (the block has
    # finished ones only). talk/awareness.py passes False on a game turn with [talk] episodes on.
    recent: bool = True


@dataclass(frozen=True)
class CardSources:
    """A borrowed connection plus optional already-observed runtime state.

    world follows WorldView's read surface. game is a per-guid observation mapping
    for area/instance/combat facts a future bridge observer actually receives.
    bank_snapshot follows the control endpoint's cached bank reply, never a fetch.
    holds, when supplied, is a detached sequence of BodyHold-like records. None
    requests the durable reservation view; it never invokes BodyLedger callbacks.
    """
    conn: sqlite3.Connection
    world: object | None = None
    game: object | None = None
    bank_snapshot: dict | None = None
    holds: tuple | None = None
    clock: object | None = None


@dataclass(frozen=True)
class Part:
    key: str
    title: str
    lines: tuple[str, ...]

    def render(self) -> str:
        return self.title + ":\n" + "\n".join("- " + line for line in self.lines)


@dataclass(frozen=True)
class Card:
    guid: int
    parts: tuple[Part, ...]
    missing: tuple[str, ...] = ()

    def render(self, budget_tokens: int = 600) -> str:
        """Keep a priority prefix; drop entire lowest-priority parts until it fits."""
        if type(budget_tokens) is not int or budget_tokens < 0:
            raise ValueError("awareness_budget_invalid")
        texts = [part.render() for part in self.parts]
        while texts and estimate_tokens("\n\n".join(texts)) > budget_tokens:
            texts.pop()
        return "\n\n".join(texts)


def _text(value, cap=500):
    if not isinstance(value, str) or len(value) > cap:
        return ""
    clean = "".join(c for c in strip_wow_markup(value) if c.isprintable() or c.isspace())
    return " ".join(clean.split())


def _json(value, default=None):
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _ids(value):
    return tuple(sorted({v for v in value if type(v) is int and 0 < v <= 0xFFFFFFFF})) \
        if isinstance(value, (tuple, list, set, frozenset)) else ()


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _uint(value):
    return value if type(value) is int and 0 <= value <= 0xFFFFFFFF else "unknown"


def _old_schema(exc):
    return str(exc).startswith(("no such table:", "no such column:", "no such module:"))


class _Reader:
    def __init__(self, conn):
        self.conn = conn
        self.tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.missing = set()
        self.facts = None  # the member's persona facts, once card() has read her row
        self.persona = None  # and that row's JSON

    def rows(self, tables, sql, params=()):
        absent = set(tables) - self.tables
        if absent:
            self.missing.update(absent)
            return []
        try:
            cur = self.conn.execute(sql, params)
            names = [column[0] for column in cur.description]
            return [dict(zip(names, row)) for row in cur.fetchall()]
        except sqlite3.OperationalError as exc:
            if _old_schema(exc):
                self.missing.update(tables)
                return []
            raise


def _sources(value):
    if isinstance(value, CardSources):
        return value
    if isinstance(value, sqlite3.Connection):
        return CardSources(value)
    store = getattr(value, "store", value)
    conn = store.conn
    cached = getattr(getattr(value, "control", None), "_bank_cache", None)
    bank = cached[1] if isinstance(cached, tuple) and len(cached) == 2 else None
    return CardSources(conn, world=getattr(value, "world", None), bank_snapshot=bank,
                       clock=getattr(value, "clock", None))


def _visible(channel, frm, to, guid, officer, context, readers=None):
    if not whisper_ok(channel, frm, to, speaker=guid, turn_channel=context.channel,
                      to_guid=context.to_guid, source_readers=readers, readers=context.readers):
        return False
    from leeroy_mind.discord.channels import is_group
    if is_group(channel):
        return True  # whisper_ok proved the complete current audience is historical
    if readers is not None and guid not in readers:
        return False
    if is_private(channel):
        return guid in (frm, to) and whisper_ok(channel, frm, to, speaker=guid,
            turn_channel=context.channel, to_guid=context.to_guid) and {frm, to} == {guid, context.to_guid}
    if channel in OFFICER_GAME:
        return officer and context.channel in OFFICER_GAME
    if channel == "guild":
        return True
    # Historical party, local and Discord messages need their captured audience.
    return readers is not None and guid in readers and channel == context.channel


def _context(guid, officer, ctx):
    """The Conversation part's head (the room's channel and purpose) and its lines."""
    head, lines = [], []
    if ctx.channel and _visible(ctx.channel, guid, ctx.to_guid, guid, officer, ctx, ctx.readers):
        head.append("Channel: " + _text(ctx.channel, 100))
        if purpose := _text(ctx.purpose):
            head.append("Purpose: " + purpose)
    for label, items in (("Reply to", (ctx.reply_to,) if ctx.reply_to else ()),
                         ("Thread", ctx.thread[-8:]), ("Pin", ctx.pins[:4]),
                         ("Directed at you", ctx.discord_events[-4:])):
        for item in items:
            if _visible(item.channel, item.from_guid, item.to_guid, guid, officer, ctx, item.readers):
                if text := _text(item.text):
                    if ctx.names is not None and label in {"Reply to","Thread","Pin"}:
                        text = _person(ctx,item.from_guid) + ": " + text
                    lines.append(f"{label}: {text}")
    return head, lines


def _holds(reader, source, guid, meta):
    if source.holds is not None:
        return sorted({h.owner for h in source.holds
                       if h.owner in HOLD_CODES and (h.guids is ALL or guid in _ids(h.guids))})
    codes = set()
    for row in reader.rows(("realm_action",),
            "SELECT owner,reserved_manifest,role,policy,kind,state,evidence FROM realm_action WHERE role='root' "
            "AND state NOT IN ('completed','not_sent') AND transport_state<>'not_entered'"):
        manifest = _json(row["reserved_manifest"])
        # A failed leave's release proof frees those members, as the mind's own holds read it.
        if guid in _ids(manifest) and guid not in released_members(
                row["role"], row["policy"], row["kind"], row["state"], row["evidence"], manifest):
            codes.add(row["owner"] if row["owner"] in HOLD_CODES else "realm")
    for key, code, field in (("tg:lab:owned", "training", "guids"),
                             ("tg:benchmark:active", "benchmark", "members")):
        value = _json(meta.get(key))
        if isinstance(value, dict) and guid in _ids(value.get(field)):
            if key != "tg:lab:owned" or value.get("phase") != "complete":
                codes.add(code)
    return sorted(codes)


def _person(ctx,guid):
    return ctx.names.get(guid,"someone") if ctx.names is not None else f"#{guid}"


def _when(ctx,ts,now):
    if ctx.names is None:
        return f"at {ts:g}"
    age = abs(now-ts)
    if age < 60:
        return "just now" if ts<=now else "in under a minute"
    scale,label = (86400,"day") if age>=86400 else (3600,"hour") if age>=3600 else (60,"min")
    count = int(age//scale)
    text = f"{count} {label}" + ("s" if label!="min" and count!=1 else "")
    return text+" ago" if ts<=now else "in "+text


def _named(table, key):
    """table[key] for an int key; None for anything else a payload may hold."""
    return table.get(key) if type(key) is int else None


def _place(world, guid, member):
    """Her zone and map from the world, and whether the map was seen at least as late as the
    zone (WorldView.place_of; the talk caller's snapshot carries hers). A world without it has
    both from one observation."""
    place_of = getattr(world, "place_of", None)
    place = place_of(guid) if callable(place_of) else None
    return tuple(place) if place is not None else (member.zone, member.map, True)


def _bare(name):
    """A place's name as compared: casefolded, without a leading "the" ("The Ruby Sanctum" is
    the map table's "Ruby Sanctum", "Halls of Lightning" its "the Halls of Lightning")."""
    name = name.casefold()
    return name[4:] if name.startswith("the ") else name


def _location(zone, map_name):
    """"Orgrimmar, Kalimdor"; a zone named like its instance once, as the zone ("Naxxramas",
    "The Ruby Sanctum"); either alone."""
    if zone and map_name and _bare(zone) != _bare(map_name):
        return f"{zone}, {map_name}"
    return zone or map_name or ""


def _fight(seconds):
    s = round(seconds)
    return f"{s} s" if s < 60 else f"{s // 60}:{s % 60:02d}"


def _recent(events, guid, ctx, now, zone_names):
    """Her Recent events, newest first, at most RECENT_LINES lines: emotes at her, her loot,
    achievements and deaths, and her group's boss kills, each boss named (wow.boss_name) with the
    fight's length by the server's clock when its engage was seen. Two or more kills are one line,
    as are two or more deaths in one place by one cause. ctx.recent False leaves out EPISODE_KINDS."""
    named = ctx.names is not None
    killed = [(r["ts"], p) for r, p in events if r["type"] == "pvp_kill" and p.get("victim") == guid]
    engages = [p for r, p in events if r["type"] == "boss" and p.get("state") == "engaged"]
    groups = {}  # key -> [(ts, text)], newest first, in the order of each key's newest event
    for row, payload in events:
        kind, ts = row["type"], row["ts"]
        if kind in EPISODE_KINDS and not ctx.recent:
            continue
        key, text = ("line", row["id"]), ""
        if kind == "text_emote" and payload.get("target_guid") == guid:
            code = payload.get("emote", "")
            private_pair = ctx.channel=="whisper" and ctx.to_guid==payload.get("guid")
            if not (isinstance(code,str) and _CODE.fullmatch(code) and
                    (private_pair or ctx.channel=="say" and code not in ROMANTIC_EMOTES)):
                continue
            text = f"Emote {code} from {_person(ctx,_uint(payload.get('guid')))} {_when(ctx,ts,now)}"
        elif kind == "loot_won" and payload.get("guid") == guid:
            item = _text(payload.get("name")) or "an item" if named else f"item #{_uint(payload.get('item_id'))}"
            text = f"Received {item} {_when(ctx,ts,now)}"
        elif kind == "achievement" and payload.get("guid") == guid:
            name = (_text(payload.get("name")) or "an achievement" if named
                    else f"achievement #{_uint(payload.get('achievement_id'))}")
            text = f"Earned {name} {_when(ctx,ts,now)}"
        elif kind == "death" and payload.get("guid") == guid:
            cause = next((p for at, p in killed if abs(at - ts) <= PVP_DEATH_S), None)
            if not named:
                place = f"map #{_uint(payload.get('map'))}"
            else:  # killed by a player: the zone she was killed in, else the map
                place = ((_named(zone_names, cause.get("zone")) if cause else None)
                         or _named(MAP_NAMES, payload.get("map")) or "")
            key = ("death", place, cause is not None)
        elif kind == "boss" and payload.get("state") == "killed" and guid in _ids(payload.get("members")):
            map_id, boss_id = payload.get("map"), payload.get("boss_id")
            fight = type(map_id) is int and type(boss_id) is int
            if fight and (map_id, boss_id) in NON_FIGHT_STEPS:
                continue  # a gauntlet or an intro stage, not a fight
            if not named:
                text = f"map #{_uint(map_id)}, boss #{_uint(boss_id)}"
            else:
                given = _text(payload.get("boss_name"))
                text = boss_name(map_id, boss_id, given) if fight else given or "the boss"
            end = payload.get("ts")
            start = max((e["ts"] for e in engages if type(e.get("ts")) is int and type(end) is int
                         and e["ts"] < end and (e.get("instance_id"), e.get("boss_id"))
                         == (payload.get("instance_id"), boss_id)), default=None)
            if start is not None:
                text += f" ({_fight((end - start) / 1000)})"
            key = ("boss",)
        else:
            continue
        groups.setdefault(key, []).append((ts, text))
    return [_recent_line(key, items, ctx, now) for key, items in list(groups.items())[:RECENT_LINES]]


def _recent_line(key, items, ctx, now):
    when = _when(ctx, items[0][0], now)
    if key[0] == "boss":
        kills = [text for _, text in reversed(items)]  # in the order they died
        if len(kills) == 1:
            return f"Boss kill: {kills[0]} {when}"
        minutes = max(1, round((items[0][0] - items[-1][0]) / 60))
        return f"{len(kills)} boss kills in {minutes} min: {', '.join(kills)}; the last {when}"
    if key[0] == "death":
        _, place, by_player = key
        where = f" in {place}" if place else ""
        if len(items) == 1:
            return f"Died{where}" + (" (killed by a player)" if by_player else "") + f" {when}"
        return (f"Died {len(items)} times{where}" + (" (killed by players)" if by_player else "")
                + f"; the last {when}")
    return items[0][1]


def _game(reader, source, guid, meta, now, ctx):
    roster = reader.rows(("cast_member",), "SELECT * FROM cast_member WHERE guid=?", (guid,))
    observed = dict(roster[0]) if roster else {}
    world = source.world
    member = getattr(world, "members", {}).get(guid)
    map_current = True  # the map was seen at least as late as the zone
    if member is not None:
        zone, map_id, map_current = _place(world, guid, member)
        observed.update(online=guid in world.online, map=map_id, zone=zone)
    current = member is not None
    raw = reader.rows(("game_event",),
        "SELECT id,ts,type,payload FROM game_event WHERE ts BETWEEN ? AND ? AND json_valid(payload) "
        "AND (guid=? OR type IN ('group','hello') OR "
        "(type='text_emote' AND json_extract(payload,'$.target_guid')=?) OR "
        "(type='pvp_kill' AND json_extract(payload,'$.victim')=?) OR "
        "(type='boss' AND EXISTS (SELECT 1 FROM json_each(payload,'$.members') WHERE value=?))) "
        "ORDER BY ts DESC,id DESC LIMIT 80", (now-RECENT_S, now, guid, guid, guid, guid))
    events = [(r, _json(r["payload"], {})) for r in raw]
    events = [(r, p) for r, p in events if isinstance(p, dict)]
    if not current:
        event = next(((r, p) for r, p in events if r["type"] == "zone" and p.get("guid") == guid), None)
        if event and event[0]["ts"] >= observed.get("updated", 0):
            observed["zone"] = event[1].get("zone_id", observed.get("zone", "unknown"))
            # a zone event from an older native carries no map (Zone.map -1): the stored map
            # may then be another continent's
            if type(event[1].get("map")) is int and event[1]["map"] >= 0:
                observed["map"] = event[1]["map"]
            else:
                map_current = False
        presence = next(((r, p) for r, p in events if r["type"] in ("login", "logout")
                         and p.get("guid") == guid), None)
        if presence and presence[0]["ts"] >= observed.get("updated", 0):
            observed["online"] = presence[0]["type"] == "login"
    group = getattr(world, "group", None)
    if world is not None:
        members = _ids((*getattr(group, "members", ()), getattr(group, "leader_guid", 0)))
        raid = bool(getattr(group, "raid", False))
    else:
        latest = next((p for r, p in events if r["type"] in ("group", "hello")), {})
        members = _ids((*latest.get("members", ()), latest.get("leader_guid", 0))) \
            if isinstance(latest.get("members", ()), (list, tuple)) else ()
        raid = latest.get("raid") is True
    human = int(meta.get("human_guid", "0")) if str(meta.get("human_guid", "0")).isdecimal() else 0
    if type(getattr(world, "human_guid", None)) is int and world.human_guid > 0:
        human = world.human_guid
    extra = (source.game or {}).get(guid, {})
    extra = extra if isinstance(extra, dict) else {}
    area = extra.get("area") if type(extra.get("area")) is int and extra["area"] >= 0 else "unknown"
    instance = extra.get("instance_id") if type(extra.get("instance_id")) is int and extra["instance_id"] >= 0 else "unknown"
    instance_observed = False
    if instance == "unknown":
        encounter = next((p for r, p in events if r["type"] == "boss"
                          and guid in _ids(p.get("members")) and p.get("map") == observed.get("map")), None)
        if encounter and type(encounter.get("instance_id")) is int and encounter["instance_id"] > 0:
            instance, instance_observed = encounter["instance_id"], True
    online = observed.get("online")
    for key in ("map", "zone"):
        if type(observed.get(key)) is not int or observed[key] < 0:
            observed[key] = "unknown"
    state = "online" if online in (1, True) else "offline" if online in (0, False) else "unknown"
    lines = [f"Member #{guid}: {state}" + (" (current observer)" if current else " (last stored observation)"),
             f"Map: {observed.get('map', 'unknown')}; zone: {observed.get('zone', 'unknown')}; "
             f"area: {area}; instance: {instance}" + (" (last encounter)" if instance_observed else "")]
    zone_names = {}  # her zones' names, newest first
    if ctx.names is not None:
        zones = reader.rows(("game_event",),"SELECT payload FROM game_event WHERE type='zone' AND guid=? "
            "AND ts BETWEEN ? AND ? ORDER BY ts DESC,id DESC LIMIT 16",(guid,now-7*DAY_S,now))
        for r in zones:
            if isinstance(p := _json(r["payload"]), dict) and type(p.get("zone_id")) is int \
                    and (name := _text(p.get("zone_name"))):
                zone_names.setdefault(p["zone_id"], name)
        # the map only while it goes with the zone; nothing for what is not known
        where = _location(_named(zone_names, observed["zone"]),
                          _named(MAP_NAMES, observed["map"]) if map_current else None)
        lines = [f"{_person(ctx,guid)}: {state}"] + ([f"Location: {where}"] if where else [])
    combat = extra.get("combat")
    if type(combat) is bool:  # a state nobody observed is left out, never "unknown"
        lines.append("Combat: " + ("in combat" if combat else "rest"))
    if guid in members and human in members:
        lines.append(("His raid" if raid else "His group") + ": " + ", ".join(_person(ctx,g) for g in members))
    else:
        lines.append("His group: " + ("not in it" if world is not None or members else "unknown"))
    codes = _holds(reader, source, guid, meta)
    if codes:  # like an unknown combat state, "none recorded" says nothing: a hold is written
        lines.append("Holds: " + ", ".join(codes))
    return lines, _recent(events, guid, ctx, now, zone_names), human


def _match(reader, source, guid, human, now, ctx, meta):
    """Her battleground (talk/battleground.py): the live match she is in, else her last one
    within six hours; in game and in Discord alike, her own vantage whatever the room. One read:
    the worldserver's start comes from the card's own meta read. A game card with ctx.recent False
    takes only a finished match that ended EPISODE_WINDOW_S ago or longer (the "What just happened"
    block has the newer ones); a live match is never filtered (match_lines' ended_before)."""
    world = source.world
    if type(getattr(world, "human_guid", None)) is int and world.human_guid > 0:
        human = world.human_guid
    if "game_event" not in reader.tables:
        reader.missing.add("game_event")
        return []
    names = ctx.names or {}
    # with no name for him in the map, what the guild calls him by default (HumanIdentity.called)
    called = (names.get(human) or "the guild master") if ctx.names is not None else f"#{human}"
    try:
        boot = load_boot(meta.get(BOOT_KEY))
        ended_before = None if ctx.recent or is_discord(ctx.channel) else now - EPISODE_WINDOW_S
        return match_lines(reader.conn, guid=guid, human=human, now=now, names=names, called=called,
                           ended_before=ended_before, boot=boot[0] if boot else None)
    except sqlite3.OperationalError as exc:
        if not _old_schema(exc):
            raise
        reader.missing.add("game_event")
        return []


def _claims(reader, guid, officer, ctx, now):
    if "member_claim" not in reader.tables:
        reader.missing.add("member_claim")
        return []
    candidates = None
    if ctx.embedding is not None and "member_claim_vec" in reader.tables:
        try:
            candidates = [claim for claim, _ in nearest(reader.conn, guid, ctx.embedding, k=8, now=now)]
        except sqlite3.OperationalError as exc:
            if not _old_schema(exc):
                raise
            reader.missing.add("member_claim_vec")
    if candidates is None:
        candidates = [SimpleNamespace(**r) for r in reader.rows(("member_claim",),
            "SELECT id,kind,subject,text,source,source_line FROM member_claim WHERE guid=? "
            "AND first_seen<=? AND superseded_by IS NULL AND (expires IS NULL OR expires>?) "
            "ORDER BY last_seen DESC,id DESC LIMIT 8", (guid, now, now))]
    # The persona outranks what she said in chat: a claim contradicting it (an echo of his words,
    # an invented family) is never shown to her as her own. card() read her persona's facts.
    facts = getattr(reader, "facts", None)
    if facts is not None and any(persona_conflicts(c.text, facts, claim=True) for c in candidates):
        # his own edits of her life win: read only when a claim is about to be hidden
        facts = facts_of_json(reader.persona, owner=owner_texts(reader.conn, guid))
        candidates = [c for c in candidates if not persona_conflicts(c.text, facts, claim=True)]
    ids = [c.source_line for c in candidates if c.source_line is not None]
    provenance = {r["id"]: r for r in reader.rows(("chat_line",),
        "SELECT id,channel,from_guid,to_guid,audience FROM chat_line "
        "WHERE id IN (SELECT value FROM json_each(?)) AND ts<=?",
        (json.dumps(ids), now))} if ids else {}
    out = []
    for claim in candidates:
        if getattr(claim, "first_seen", now) > now:
            continue
        line = provenance.get(claim.source_line)
        # Owner corrections inherit their cited line's visibility. Unscoped corrections
        # have no proof that this conversation may disclose them.
        if line is None or claim.source == "chat" and line["from_guid"] != guid:
            continue
        readers = tuple(_ids(_json(line['audience']))) if line['audience'] is not None else None
        visible = (claim_visible(source_channel=line['channel'], source_from=line['from_guid'],
            source_to=line['to_guid'], source_readers=readers, draft_channel=ctx.channel,
            speaker=guid, to_guid=ctx.to_guid, officer=officer, cross_medium=True,
            draft_readers=ctx.readers)
            if ctx.server and not same_medium(line['channel'], ctx.channel) else
            _visible(line['channel'], line['from_guid'], line['to_guid'], guid, officer, ctx, readers))
        if not visible:
            continue
        if text := _text(claim.text):
            out.append(f"{claim.kind}: {text}")
    return out


def _drama(reader, guid, officer, ctx, now):
    out = []
    rows = reader.rows(("feud",),
            "SELECT id,a,b,started,ended,evidence FROM feud WHERE (a=? OR b=?) "
            "AND (ended IS NULL OR ended>=?) ORDER BY started DESC,id DESC LIMIT 4",
            (guid, guid, now-7*DAY_S))
    evidence = {row["id"]: _json(row["evidence"], []) for row in rows}
    valid = {key: refs for key, refs in evidence.items() if isinstance(refs, list) and 0 < len(refs) <= 16
             and all(isinstance(ref, str) and re.fullmatch(r"(?:chat|encounter):[1-9][0-9]*", ref)
                     for ref in refs)}
    ids = {kind: sorted({int(ref.split(":")[1]) for refs in valid.values() for ref in refs
                        if ref.startswith(kind + ":")}) for kind in ("chat", "encounter")}
    lines = {r["id"]: r for r in reader.rows(("chat_line",),
            "SELECT id,channel,from_guid,to_guid FROM chat_line WHERE id IN (SELECT value FROM json_each(?))",
            (json.dumps(ids["chat"]),))} if ids["chat"] else {}
    scenes = {r["id"]: r for r in reader.rows(("encounter",),
        "SELECT id,a,b,private FROM encounter WHERE id IN (SELECT value FROM json_each(?))",
        (json.dumps(ids["encounter"]),))} if ids["encounter"] else {}
    # Match the knowledge ledger's secret-fact rule without invoking its Store
    # transaction wrappers or walking unbounded provenance graphs.
    roots = [f"feud:{r['id']}" for r in rows] + [f"encounter:{i}" for i in ids["encounter"]]
    secrets = {r["root"] for r in reader.rows(("fact",),
        "SELECT DISTINCT root FROM fact WHERE secret=1 AND root IN (SELECT value FROM json_each(?))",
        (json.dumps(roots),))} if roots and "fact" in reader.tables else set()
    if "fact" in reader.missing:
        return []
    def visible(ref):
        kind, number = ref.split(":")
        row = (lines if kind == "chat" else scenes).get(int(number))
        if row is None:
            return False
        if kind == "chat":
            return _visible(row["channel"], row["from_guid"], row["to_guid"], guid, officer, ctx)
        if is_discord(ctx.channel):
            return False  # encounters have no Discord provenance in D1
        if guid not in (row["a"], row["b"]) or row["private"] not in (0, 1):
            return False
        partner = row["b"] if row["a"] == guid else row["a"]
        return scope_ok(SimpleNamespace(owner=guid, scope="private" if row["private"] or ref in secrets else "open",
                                       scope_with=partner), turn_channel=ctx.channel, to_guid=ctx.to_guid)
    for row in rows:
        if row["id"] not in valid or not all(visible(ref) for ref in valid[row["id"]]):
            continue
        other = row["b"] if row["a"] == guid else row["a"]
        if f"feud:{row['id']}" in secrets and not scope_ok(
                SimpleNamespace(owner=guid, scope="secret", scope_with=other),
                turn_channel=ctx.channel, to_guid=ctx.to_guid):
            continue
        label = "Disagreement" if ctx.names is not None else f"Feud #{row['id']}"
        out.append(f"{label} with {_person(ctx,other)}: " + ("active" if row["ended"] is None else "ended"))
    return out


def _directed_emotes(reader, guid, human, ctx, now):
    lines = []
    for row in reader.rows(('game_event',), "SELECT payload,ts FROM game_event WHERE type='text_emote' "
            'AND guid=? AND ts BETWEEN ? AND ? ORDER BY ts DESC,id DESC LIMIT 32', (human,now-3600,now)):
        payload = _json(row['payload'], {})
        if not isinstance(payload, dict) or payload.get('guid') != human or payload.get('target_guid') != guid:
            continue
        code = payload.get('emote')
        if isinstance(code, str) and code in ROMANTIC_EMOTES and not (is_private(ctx.channel) and ctx.to_guid == human):
            continue
        if isinstance(code, str) and _CODE.fullmatch(code):
            lines.append(f'Directed at you: Emote {code} from {_person(ctx,human)} {_when(ctx,row["ts"],now)}')
        if len(lines) == 4:
            break
    return lines


def _officers_room(officer, ctx):
    """Whether the officers' business may reach this turn: an officers' channel in either medium
    (game officer chat, their voice room, an officers' Discord channel), for an officer, as #265's
    officers' audience reaches. Never a group DM, a whisper, a DM or a public room."""
    return officer and is_officer_channel(ctx.channel)


def _decisions(reader, guid, officer, ctx, now):
    """Decisions that touch her (in effect, settled, or proposed with her position), her vote or
    position on each, and the open polls she votes in. Officers' business only in officers' rooms."""
    from leeroy_mind.decisions import apply
    tables = ("guild_decision", "guild_poll", "guild_poll_vote")
    if not set(tables) <= reader.tables:
        reader.missing.update(set(tables) - reader.tables)
        return []
    room = _officers_room(officer, ctx)
    name = lambda g: _person(ctx, g)  # noqa: E731
    votes = {r["poll"]: r for r in reader.rows(("guild_poll_vote",),
             "SELECT poll,option,why FROM guild_poll_vote WHERE member=? AND ts<=?", (guid, now))}
    def stand(poll, private, positions):
        if private and not room:
            return ""
        if poll in votes:
            return f"; you voted {_text(votes[poll]['option'], 40)} ({_text(votes[poll]['why'], 40) or 'no reason given'})"
        mine = next((p for p in positions if isinstance(p, dict) and p.get("guid") == guid), None)
        if mine and isinstance(mine.get("side"), str) and isinstance(mine.get("why"), str):
            return f"; your position: {_text(mine['side'], 40)} ({_text(mine['why'], 40)})"
        return ""
    lines = []
    for row in reader.rows(("guild_decision",), "SELECT d.*,(SELECT channel FROM guild_poll WHERE id=d.poll) "
            "AS poll_channel FROM guild_decision d WHERE d.status IN ('proposed','settled','in_effect') "
            "AND d.proposed<=? ORDER BY coalesce(d.effect,d.settled,d.proposed) DESC,d.id DESC LIMIT 64", (now,)):
        if ctx.decision_kinds is not None and row["kind"] not in ctx.decision_kinds:
            continue  # a kind switched off is not in force, whatever its row still says
        message = reader.rows(("discord_message",), "SELECT channel FROM discord_message WHERE id=?",
                              (row["message"],)) if row["message"] else []
        message = message[0]["channel"] if message else None
        if apply.officers_only(row, message) and not room:
            continue
        positions = _json(row["positions"], [])
        positions = positions if isinstance(positions, list) else []
        mine = stand(row["poll"], apply.positions_private(row, message, row["poll_channel"]), positions)
        if not apply.touches(row, guid) or row["status"] == "proposed" and not mine:
            continue
        lines.append(f"{apply.LABELS[row['kind']]} {apply.STATES[row['status']]}: "
                     f"{_text(apply.summary(row, name, guid), 200)}{mine}")
        if len(lines) == DECISION_LINES:
            break
    polls = []
    for row in reader.rows(("guild_poll",), "SELECT * FROM guild_poll WHERE status='open' AND opened<=? "
                           "AND closes>? ORDER BY closes,id LIMIT 32", (now, now)):
        voters = _json(row["voters"], [])
        if not isinstance(voters, list) or guid not in voters or apply.private_channel(row["channel"]) and not room:
            continue
        if ctx.decision_kinds is not None and row["kind"] is not None and row["kind"] not in ctx.decision_kinds:
            continue
        options = _json(row["options"], [])
        options = [o for o in options if isinstance(o, str)] if isinstance(options, list) else []
        positions = _json(row["positions"], [])
        mine = stand(row["id"], apply.private_channel(row["channel"]), positions if isinstance(positions, list) else [])
        polls.append(f"Open poll in #{_text(row['channel'], 40)}: {_text(row['question'], 200)} "
                     f"(options: {', '.join(_text(o, 40) for o in options)})" + (mine or "; you have not voted"))
        if len(polls) == POLL_LINES:
            break
    return lines[:DECISION_LINES - len(polls)] + polls


def _holidays(reader, ctx, now):
    """The server's own events from culture's cached calendar and the bridge's start/stop."""
    from leeroy_mind.culture import wowcal
    values = {r["key"]: r["value"] for r in reader.rows(("meta",), "SELECT key,value FROM meta WHERE key IN "
              "(SELECT value FROM json_each(?))", (json.dumps(wowcal.META_KEYS),))}
    lines = []
    for event, on in wowcal.from_meta(values, now=now, ahead_days=wowcal.CARD_AHEAD_DAYS)[:wowcal.CARD_ROWS]:
        if on:
            lines.append(f"Server event: {event.name}, on now" +
                         (f", ends {_when(ctx, event.ends, now)}" if event.ends is not None else ""))
        elif event.starts <= now + wowcal.CARD_AHEAD_DAYS * DAY_S:
            lines.append(f"Server event: {event.name}, starts {_when(ctx, event.starts, now)}")
    return lines


def card(app_or_stores, guid: int, *, context: CardContext) -> Card:
    """Read one member's card. The caller owns the connection and its snapshot/transaction."""
    if type(guid) is not int or not 0 < guid <= 0xFFFFFFFF:
        raise ValueError("awareness_guid_invalid")
    source = _sources(app_or_stores)
    now = context.now if context.now is not None else source.clock.now() if source.clock else time.time()
    if not _number(now):
        raise ValueError("awareness_time_invalid")
    reader = _Reader(source.conn)
    tier = ("COALESCE((SELECT tier FROM persona_tier WHERE guid=p.guid),'cast')"
            if "persona_tier" in reader.tables else "'cast'")
    roles = reader.rows(("persona_core",), "SELECT CASE WHEN json_valid(json) THEN "
        "json_extract(json,'$.play.guild_role') END AS role," + tier + " AS tier,"
        "CASE WHEN json_valid(json) THEN json END AS json FROM persona_core p WHERE guid=?", (guid,))
    stored = _json(roles[0]["json"]) if roles else None
    reader.persona = stored if isinstance(stored, dict) else None
    reader.facts = facts_of_json(stored) if isinstance(stored, dict) else None
    if roles and roles[0]["tier"] == "world":
        return Card(guid,(),("world_excluded",))
    meta = {r["key"]: r["value"] for r in reader.rows(("meta",),
        "SELECT key,value FROM meta WHERE key IN ('human_guid','tg:lab:owned','tg:benchmark:active',?)",
        (BOOT_KEY,))}
    officer = bool(roles and roles[0]["role"] == "officer")
    discord = is_discord(context.channel)
    human = int(meta.get('human_guid', '0')) if str(meta.get('human_guid', '0')).isdecimal() else 0
    if discord and context.server and (context.readers is None or guid not in context.readers
                                      or is_restricted(context.channel) and not is_group(context.channel) and not officer):
        return Card(guid, ())
    head, conversation = _context(guid, officer, context)
    match = _match(reader, source, guid, human, now, context, meta)
    here = ([context.self_line] if context.self_line else []) + list(context.here[:6]) if context.server and discord else []
    day = []
    if context.day_plans and {"day_plan", "day_permit"} <= reader.tables:
        from leeroy_mind.godmode.dayrun import card_lines
        day = card_lines(reader.conn, guid, now, context.names or {})
    if discord:
        here += [*context.intents[:2], *day]
    if context.server and discord:
        conversation += _directed_emotes(reader,guid,human,context,now)
    if discord and (not context.server or is_private(context.channel)):
        parts = (("match","Battleground",match),
                 ("context","Conversation",head+conversation),
                 ("here","Here",here),
                 ("claims","Your claims",_claims(reader,guid,officer,context,now)),
                 ("decisions","Guild decisions",_decisions(reader,guid,officer,context,now)
                  if context.decisions else []),
                 ("drama","Your recent guild drama",_drama(reader,guid,officer,context,now)))
        return Card(guid,tuple(Part(k,title,tuple(lines)) for k,title,lines in parts if lines),tuple(sorted(reader.missing)))
    game, recent, human = ([], [], human) if discord else _game(reader, source, guid, meta, now, context)
    if not discord:
        game = [*game, *context.intents[:2], *day]
    if context.channel == "whisper" and context.to_guid == human and human:
        for row in reader.rows(("chat_line",), "SELECT text FROM chat_line WHERE channel='whisper' "
                "AND from_guid=? AND to_guid=? AND ts BETWEEN ? AND ? ORDER BY ts DESC,id DESC LIMIT 3",
                (human, guid, now-RECENT_S, now)):
            if text := _text(row["text"]):
                recent.append("His whisper: " + text)
    parts = {} if discord else {"game": Part("game", "In game", tuple(game))}
    def add(key, title, lines):
        if lines:
            parts[key] = Part(key, title, tuple(lines))
    if context.romance_activities and context.channel == 'whisper' and context.to_guid == human and human:
        if 'bond_mood' in reader.tables:
            from leeroy_mind.bond.policy import whisper_context
            conversation += whisper_context(source.conn, guid, human, now, jealousy=context.jealousy)
    add("match", "Battleground", match)
    # a game channel's name and purpose alone say nothing its prompt does not (GAME_CHANNELS)
    add("context", "Conversation", head + conversation
        if conversation or context.channel not in GAME_CHANNELS else [])
    add("here", "Here", here)
    add("recent", "Recent events", recent)
    add("claims", "Your claims", _claims(reader, guid, officer, context, now))
    raids = reader.rows(("guild_raid",), "SELECT raid_id,raid_key,started,ended,kills,wipes FROM guild_raid "
                        "WHERE started<=? ORDER BY (ended IS NULL) DESC,started DESC,raid_id DESC LIMIT 1", (now,))
    if context.grounded:
        raids = []  # the grounding card's
    add("raid", "Guild raid", [f"{'Recorded active' if r['ended'] is None else 'Last'} raid" +
        (f" #{r['raid_id']} " if context.names is None else " ") +
        f"({_text(r['raid_key'], 80)}): {shown_kills(r['raid_key'], r['kills'])} kills, "
        f"{r['wipes']} wipes" for r in raids])
    signup = ",coalesce((SELECT json_group_array(json_array(guid,status)) FROM " \
        f"(SELECT guid,status FROM realm_rsvp WHERE event=c.event_id ORDER BY guid LIMIT {SIGNUPS_PER_EVENT})), '[]') AS signups" \
        if "realm_rsvp" in reader.tables else ",'[]' AS signups"
    calendar = reader.rows(("realm_calendar",), "WITH upcoming AS (SELECT * FROM realm_calendar "
        "WHERE state='posted' AND at>=?), selected AS (SELECT id FROM "
        "(SELECT id FROM upcoming WHERE at<=? ORDER BY at,id LIMIT 4) UNION SELECT "
        "(SELECT id FROM upcoming WHERE kind='raid' ORDER BY at,id LIMIT 1)) "
        "SELECT c.id,c.kind,c.title,c.at" + signup +
        " FROM upcoming c WHERE c.id IN (SELECT id FROM selected) ORDER BY c.at,c.id",
        (now, now+14*DAY_S))
    if context.grounded:
        calendar = [r for r in calendar if r['kind'] != 'raid']  # the grounding card's
    next_raid = next((r['id'] for r in calendar if r['kind'] == 'raid'), None)
    upcoming = ([f"{'Next raid' if r['id']==next_raid else 'Event'}" +
        (f" #{r['id']} " if context.names is None else " ") +
        f"{_when(context,r['at'],now)}: {_text(r['title'])}; signups (up to {SIGNUPS_PER_EVENT}) " + ", ".join(
            f"{_person(context,g)} {_text(status, 40)}" for g, status in _json(r['signups'], [])) for r in calendar]
        + (_holidays(reader, context, now) if context.holidays else []))
    # a game channel's card keeps the soonest few (events come in time order): the prompt's budget
    if context.channel in GAME_CHANNELS and len(upcoming) > GAME_CALENDAR_LINES:
        keep = set(range(GAME_CALENDAR_LINES))
        raid_at = next((i for i, r in enumerate(calendar) if r['id'] == next_raid), None)
        if raid_at is not None and raid_at not in keep:  # the next guild raid always stays
            keep = set(range(GAME_CALENDAR_LINES - 1)) | {raid_at}
        upcoming = [x for i, x in enumerate(upcoming) if i in keep]
    add("calendar", "Upcoming calendar", upcoming)
    standing = []
    dkp_sql = ("WITH b AS (SELECT guid,sum(delta) AS balance FROM dkp_ledger GROUP BY guid) "
               "SELECT balance,1+(SELECT count(*) FROM b other WHERE other.balance>b.balance) AS place "
               "FROM b WHERE guid=?")
    attendance_sql = "SELECT status,count(*) AS n FROM guild_attendance WHERE guid=? GROUP BY status"
    if {"dkp_ledger", "guild_attendance"} <= reader.tables:
        # both in one read, so the card stays within its bounded reads; apart on an older database
        both = reader.rows(("dkp_ledger", "guild_attendance"),
            f"SELECT 'dkp' AS part,balance AS a,place AS b FROM ({dkp_sql}) "
            f"UNION ALL SELECT 'attendance',status,n FROM ({attendance_sql}) ORDER BY 1,2", (guid, guid))
        dkp = [{"balance": r["a"], "place": r["b"]} for r in both if r["part"] == "dkp"]
        attendance = [{"status": r["a"], "n": r["b"]} for r in both if r["part"] == "attendance"]
    else:
        dkp = reader.rows(("dkp_ledger",), dkp_sql, (guid,))
        attendance = reader.rows(("guild_attendance",), attendance_sql + " ORDER BY status", (guid,))
    if dkp and not context.grounded:  # grounded: the grounding card says her DKP
        standing.append(f"DKP: {dkp[0]['balance']:g}; rank {dkp[0]['place']}")
    if context.attendance:
        standing.extend(f"Attendance: {r['n']} {r['status']}" for r in attendance)
    add("standing", "Your standing", standing)
    if context.decisions:
        add("decisions", "Guild decisions", _decisions(reader, guid, officer, context, now))
    bank = []
    snapshot = source.bank_snapshot
    if isinstance(snapshot, dict) and type(snapshot.get("money")) is int and snapshot["money"] >= 0 \
            and _number(snapshot.get("read_at")) and 0 <= now-snapshot["read_at"] <= RECENT_S:
        bank.append(f"Balance: {snapshot['money']} copper, observed {_when(context,snapshot['read_at'],now)}")
    bank.extend(f"Recorded {r['dir']} movements in the last week: {r['n']}" for r in reader.rows(
        ("realm_bank",), "SELECT dir,count(*) AS n FROM realm_bank WHERE ts BETWEEN ? AND ? "
        "GROUP BY dir ORDER BY dir", (now-7*DAY_S, now)))
    if bank and not any(line.startswith("Balance:") for line in bank):
        bank.insert(0, "Current balance: unknown")
    if not discord or officer and is_officer_channel(context.channel):
        add("bank", "Guild bank", bank)
    add("drama", "Your recent guild drama", _drama(reader, guid, officer, context, now))
    return Card(guid, tuple(parts[key] for key in PRIORITY if key in parts), tuple(sorted(reader.missing)))
